#!/usr/bin/env python3
"""
Integrate SUSFS v2.4.0 glue cleanly into official KernelSU-Next (legacy branch, UAPI 7).
"""
from pathlib import Path
import sys

KSU_DIR = Path("KernelSU-Next/kernel")


def patch_file(rel_path: str, transform):
    p = KSU_DIR / rel_path
    if not p.exists():
        print(f"[ERROR] Missing file: {p}", file=sys.stderr)
        sys.exit(1)
    orig = p.read_text()
    updated = transform(orig)
    if updated == orig:
        print(f"[SKIP] {rel_path} already patched")
    else:
        p.write_text(updated)
        print(f"[OK] Patched {rel_path}")


def require_replace(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        print(f"[ERROR] Pattern not found for {label}", file=sys.stderr)
        sys.exit(1)
    return text.replace(old, new, 1)


def patch_kconfig(t: str) -> str:
    if "config KSU_SUSFS" in t:
        return t
    susfs_menu = """
menu "KernelSU - SUSFS"
config KSU_SUSFS
    bool "KernelSU addon - SUSFS"
    depends on KSU
    depends on THREAD_INFO_IN_TASK
    default y
    help
        Patch and Enable SUSFS to kernel with KernelSU.

config KSU_SUSFS_SUS_PATH
    bool "Enable to hide suspicious path (NOT recommended)"
    depends on KSU_SUSFS
    default y
    help
        - Allow hiding the user-defined path and all its sub-paths from various system calls.

config KSU_SUSFS_SUS_MOUNT
    bool "Enable to hide suspicious mounts"
    depends on KSU_SUSFS
    default y
    help
        - Allow hiding the user-defined mount paths from /proc/self/[mounts|mountinfo|mountstat].

config KSU_SUSFS_SUS_KSTAT
    bool "Enable to spoof suspicious kstat"
    depends on KSU_SUSFS
    default y
    help
        - Allow spoofing the kstat of user-defined file/directory.

config KSU_SUSFS_SPOOF_UNAME
    bool "Enable to spoof uname"
    depends on KSU_SUSFS
    default y
    help
        - Allow spoofing the string returned by uname syscall to user-defined string.

config KSU_SUSFS_ENABLE_LOG
    bool "Enable logging susfs log to kernel"
    depends on KSU_SUSFS
    default y
    help
        - Allow logging susfs log to kernel, uncheck it to completely disable all susfs log.

config KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS
    bool "Enable to automatically hide ksu and susfs symbols from /proc/kallsyms"
    depends on KSU_SUSFS
    default y
    help
        - Automatically hide ksu and susfs symbols from '/proc/kallsyms'.

config KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
    bool "Enable to spoof /proc/bootconfig (gki) or /proc/cmdline (non-gki)"
    depends on KSU_SUSFS
    default y
    help
        - Spoof the output of /proc/bootconfig (gki) or /proc/cmdline (non-gki) with a user-defined file.

config KSU_SUSFS_OPEN_REDIRECT
    bool "Enable to redirect a path to be opened with another path (experimental)"
    depends on KSU_SUSFS
    default y
    help
        - Allow redirecting a target path to be opened with another user-defined path.

config KSU_SUSFS_SUS_MAP
    bool "Enable to hide some mmapped real file from different proc maps interfaces"
    depends on KSU_SUSFS
    default y
    help
        - Allow hiding mmapped real file from /proc/<pid>/[maps|smaps|smaps_rollup|map_files|mem|pagemap].

config KSU_SUSFS_PRIORITY_UID_FILTER
    bool "Enable SUSFS priority UID filter"
    depends on KSU_SUSFS
    default y
    help
        - Allow filtering priority UIDs in SUSFS v2.4.0.

endmenu
"""
    idx = t.rfind("\nendmenu")
    if idx == -1:
        print("[ERROR] Could not find final endmenu in Kconfig", file=sys.stderr)
        sys.exit(1)
    return t[:idx] + susfs_menu + t[idx:]


def patch_kbuild(t: str) -> str:
    if "SUSFS_VERSION" in t:
        return t
    susfs_banner = """
## For susfs stuff ##
ifeq ($(shell test -e $(srctree)/fs/susfs.c; echo $$?),0)
$(eval SUSFS_VERSION=$(shell cat $(srctree)/include/linux/susfs.h | grep -E '^#define SUSFS_VERSION' | cut -d' ' -f3 | sed 's/"//g'))
$(info )
$(info -- SUSFS_VERSION: $(SUSFS_VERSION))
else
$(info -- You have not integrated susfs in your kernel yet.)
$(info -- Read: https://gitlab.com/simonpunk/susfs4ksu)
endif
"""
    return t.rstrip() + "\n" + susfs_banner + "\n"


def patch_init_c(t: str) -> str:
    if "susfs_init()" in t:
        return t
    t = require_replace(
        t,
        '#include "feature/module_blacklist.h"',
        '#include "feature/module_blacklist.h"\n#ifdef CONFIG_KSU_SUSFS\n#include <linux/susfs.h>\n#endif',
        "core/init.c include",
    )
    t = require_replace(
        t,
        "\tksu_supercalls_init();",
        "#ifdef CONFIG_KSU_SUSFS\n\tsusfs_init();\n#endif\n\tksu_supercalls_init();",
        "core/init.c susfs_init",
    )
    return t


def patch_selinux_h(t: str) -> str:
    if "susfs_set_priv_app_sid" in t:
        return t
    decls = """#ifdef CONFIG_KSU_SUSFS
bool susfs_is_sid_equal(const struct cred *cred, u32 sid2);
u32 susfs_get_sid_from_name(const char *secctx_name);
u32 susfs_get_current_sid(void);
void susfs_set_zygote_sid(void);
bool susfs_is_current_zygote_domain(void);
void susfs_set_ksu_sid(void);
bool susfs_is_current_ksu_domain(void);
void susfs_set_init_sid(void);
bool susfs_is_current_init_domain(void);
void susfs_set_priv_app_sid(void);
#endif // #ifdef CONFIG_KSU_SUSFS

#endif"""
    idx = t.rfind("#endif")
    if idx == -1:
        print("[ERROR] Could not find #endif in selinux.h", file=sys.stderr)
        sys.exit(1)
    return t[:idx] + decls + t[idx + len("#endif"):]


def patch_selinux_c(t: str) -> str:
    if "susfs_set_priv_app_sid" in t:
        return t
    impl = """
#ifdef CONFIG_KSU_SUSFS
#define KERNEL_INIT_DOMAIN "u:r:init:s0"
#define KERNEL_ZYGOTE_DOMAIN "u:r:zygote:s0"
#define KERNEL_PRIV_APP_DOMAIN "u:r:priv_app:s0:c512,c768"

u32 susfs_ksu_sid = 0;
u32 susfs_init_sid = 0;
u32 susfs_zygote_sid = 0;
u32 susfs_priv_app_sid = 0;

static inline void susfs_set_sid(const char *secctx_name, u32 *out_sid)
{
	int err;

	if (!secctx_name || !out_sid) {
		pr_err("secctx_name || out_sid is NULL\\n");
		return;
	}

	err = security_secctx_to_secid(secctx_name, strlen(secctx_name), out_sid);
	if (err) {
		pr_err("failed setting sid for '%s', err: %d\\n", secctx_name, err);
		return;
	}
	pr_info("sid '%u' is set for secctx_name '%s'\\n", *out_sid, secctx_name);
}

bool susfs_is_sid_equal(const struct cred *cred, u32 sid2)
{
#if LINUX_VERSION_CODE < KERNEL_VERSION(6, 18, 0)
	const struct task_security_struct *tsec = selinux_cred(cred);
#else
	const struct cred_security_struct *tsec = selinux_cred(cred);
#endif

	if (!tsec)
		return false;
	return tsec->sid == sid2;
}

u32 susfs_get_sid_from_name(const char *secctx_name)
{
	u32 out_sid = 0;
	int err;

	if (!secctx_name) {
		pr_err("secctx_name is NULL\\n");
		return 0;
	}
	err = security_secctx_to_secid(secctx_name, strlen(secctx_name), &out_sid);
	if (err) {
		pr_err("failed getting sid from secctx_name: %s, err: %d\\n", secctx_name, err);
		return 0;
	}
	return out_sid;
}

u32 susfs_get_current_sid(void)
{
	return current_sid();
}

void susfs_set_zygote_sid(void)
{
	susfs_set_sid(KERNEL_ZYGOTE_DOMAIN, &susfs_zygote_sid);
}

bool susfs_is_current_zygote_domain(void)
{
	return unlikely(current_sid() == susfs_zygote_sid);
}

void susfs_set_ksu_sid(void)
{
	susfs_set_sid(KERNEL_SU_CONTEXT, &susfs_ksu_sid);
}

bool susfs_is_current_ksu_domain(void)
{
	return unlikely(current_sid() == susfs_ksu_sid);
}

void susfs_set_init_sid(void)
{
	susfs_set_sid(KERNEL_INIT_DOMAIN, &susfs_init_sid);
}

bool susfs_is_current_init_domain(void)
{
	return unlikely(current_sid() == susfs_init_sid);
}

void susfs_set_priv_app_sid(void)
{
	susfs_set_sid(KERNEL_PRIV_APP_DOMAIN, &susfs_priv_app_sid);
}
#endif // #ifdef CONFIG_KSU_SUSFS
"""
    return t.rstrip() + "\n" + impl


def patch_rules_c(t: str) -> str:
    if "susfs_set_priv_app_sid()" in t:
        return t
    old = """out_reset_avc:
\tsmp_mb();
\treset_avc_cache();
#endif
}"""
    new = """out_reset_avc:
\tsmp_mb();
\treset_avc_cache();
#endif
#ifdef CONFIG_KSU_SUSFS
\tsusfs_set_priv_app_sid();
\tsusfs_set_init_sid();
\tsusfs_set_ksu_sid();
\tsusfs_set_zygote_sid();
#endif // #ifdef CONFIG_KSU_SUSFS
}"""
    return require_replace(t, old, new, "selinux/rules.c apply_kernelsu_rules")


def patch_setuid_hook_c(t: str) -> str:
    if "CONFIG_KSU_SUSFS" in t:
        return t
    t = require_replace(
        t,
        '#include "compat/kernel_compat.h"',
        '#include "compat/kernel_compat.h"\n#include "selinux/selinux.h"\n#ifdef CONFIG_KSU_SUSFS\n#include <linux/susfs_def.h>\n#endif',
        "hook/setuid_hook.c includes",
    )
    helpers = """#ifdef CONFIG_KSU_SUSFS
static inline bool is_zygote_isolated_service_uid(uid_t uid)
{
	uid %= 100000;
	return (uid >= 99000 && uid < 100000);
}

static inline bool is_zygote_normal_app_uid(uid_t uid)
{
	uid %= 100000;
	return (uid >= 10000 && uid < 19999);
}

extern u32 susfs_zygote_sid;
extern struct cred *ksu_cred;
extern struct work_struct susfs_extra_works;

struct susfs_handle_setuid_tw {
	struct callback_head cb;
};

static void susfs_handle_setuid_tw_func(struct callback_head *cb)
{
	struct susfs_handle_setuid_tw *tw = container_of(cb, struct susfs_handle_setuid_tw, cb);
	const struct cred *saved = override_creds(ksu_cred);

	revert_creds(saved);
	kfree(tw);
}

static void ksu_handle_extra_susfs_work(void)
{
	struct susfs_handle_setuid_tw *tw;
	int err;

	if (work_pending(&susfs_extra_works))
		return;

	schedule_work(&susfs_extra_works);

	tw = kzalloc(sizeof(*tw), GFP_ATOMIC);
	if (!tw) {
		pr_err("susfs: No enough memory\\n");
		return;
	}

	tw->cb.func = susfs_handle_setuid_tw_func;

	err = task_work_add(current, &tw->cb, TWA_RESUME);
	if (err) {
		kfree(tw);
		pr_err("susfs: Failed adding task_work 'susfs_handle_setuid_tw', err: %d\\n", err);
	}
}
#endif // #ifdef CONFIG_KSU_SUSFS

int ksu_handle_setresuid(uid_t old_uid, uid_t new_uid)"""
    t = require_replace(
        t,
        "int ksu_handle_setresuid(uid_t old_uid, uid_t new_uid)",
        helpers,
        "hook/setuid_hook.c helpers",
    )
    t = require_replace(
        t,
        '    pr_info("handle_setresuid from %d to %d\\n", old_uid, new_uid);',
        """#ifdef CONFIG_KSU_SUSFS
    // We only interest in process spawned by zygote
    if (!susfs_is_sid_equal(current_cred(), susfs_zygote_sid)) {
        return 0;
    }
#endif // #ifdef CONFIG_KSU_SUSFS

#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
    // Check if spawned process is isolated service first, and force to do umount if so
    if (is_zygote_isolated_service_uid(new_uid)) {
        goto do_umount;
    }
#endif // #ifdef CONFIG_KSU_SUSFS_SUS_MOUNT

    pr_debug("handle_setresuid from %d to %d\\n", old_uid, new_uid);""",
        "hook/setuid_hook.c zygote check",
    )
    t = require_replace(
        t,
        "    if (ksu_is_allow_uid_for_current(new_uid)) {",
        """#ifdef CONFIG_KSU_SUSFS
    if (likely(is_zygote_normal_app_uid(new_uid) && ksu_uid_should_umount(new_uid))) {
        goto do_umount;
    }
#endif // #ifdef CONFIG_KSU_SUSFS

    if (ksu_is_allow_uid_for_current(new_uid)) {""",
        "hook/setuid_hook.c normal app umount check",
    )
    t = require_replace(
        t,
        "    // Handle kernel umount\n    ksu_handle_umount(old_uid, new_uid);\n\n    return 0;",
        """#ifdef CONFIG_KSU_SUSFS
    return 0;

do_umount:
#endif
    // Handle kernel umount
    ksu_handle_umount(old_uid, new_uid);

#ifdef CONFIG_KSU_SUSFS
    ksu_handle_extra_susfs_work();
    susfs_set_current_proc_umounted();
#endif // #ifdef CONFIG_KSU_SUSFS

    return 0;""",
        "hook/setuid_hook.c do_umount",
    )
    return t


def patch_supercall_c(t: str) -> str:
    if "SUSFS_MAGIC" in t:
        return t
    t = require_replace(
        t,
        '#include "sulog/event.h"',
        '#include "sulog/event.h"\n#ifdef CONFIG_KSU_SUSFS\n#include <linux/susfs.h>\n#endif',
        "supercall/supercall.c include",
    )
    susfs_dispatch = """#ifdef CONFIG_KSU_SUSFS
	// If magic2 is susfs and current process is root
	if (magic2 == SUSFS_MAGIC && current_uid().val == 0) {
#ifdef CONFIG_KSU_SUSFS_SUS_PATH
		if (cmd == CMD_SUSFS_ADD_SUS_PATH) {
			susfs_add_sus_path(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_ADD_SUS_PATH_LOOP) {
			susfs_add_sus_path_loop(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_SET_SUS_PATH_UID_FILTER) {
			susfs_set_sus_path_uid_filter(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
		if (cmd == CMD_SUSFS_HIDE_SUS_MNTS_FOR_NON_SU_PROCS) {
			susfs_set_hide_sus_mnts_for_non_su_procs(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
		if (cmd == CMD_SUSFS_ADD_SUS_KSTAT) {
			susfs_add_sus_kstat(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_UPDATE_SUS_KSTAT) {
			susfs_update_sus_kstat(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_ADD_SUS_KSTAT_STATICALLY) {
			susfs_add_sus_kstat(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME
		if (cmd == CMD_SUSFS_SET_UNAME) {
			susfs_set_uname(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_ENABLE_LOG
		if (cmd == CMD_SUSFS_ENABLE_LOG) {
			susfs_enable_log(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
		if (cmd == CMD_SUSFS_SET_CMDLINE_OR_BOOTCONFIG) {
			susfs_set_cmdline_or_bootconfig(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_OPEN_REDIRECT
		if (cmd == CMD_SUSFS_ADD_OPEN_REDIRECT) {
			susfs_add_open_redirect(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_SUS_MAP
		if (cmd == CMD_SUSFS_ADD_SUS_MAP) {
			susfs_add_sus_map(arg);
			return 0;
		}
#endif
#ifdef CONFIG_KSU_SUSFS_PRIORITY_UID_FILTER
		if (cmd == CMD_SUSFS_SET_PRIORITY_UID_FILTER) {
			susfs_set_priority_uid_filter(arg);
			return 0;
		}
#endif
		if (cmd == CMD_SUSFS_ENABLE_AVC_LOG_SPOOFING) {
			susfs_set_avc_log_spoofing(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_SHOW_ENABLED_FEATURES) {
			susfs_get_enabled_features(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_SHOW_VARIANT) {
			susfs_show_variant(arg);
			return 0;
		}
		if (cmd == CMD_SUSFS_SHOW_VERSION) {
			susfs_show_version(arg);
			return 0;
		}
		return 0;
	}
#endif // #ifdef CONFIG_KSU_SUSFS

	// Check if this is a request to install KSU fd"""
    return require_replace(
        t,
        "\t// Check if this is a request to install KSU fd",
        susfs_dispatch,
        "supercall/supercall.c dispatch",
    )


def patch_dispatch_c(t: str) -> str:
    if "susfs_start_sdcard_monitor_fn" in t:
        return t
    t = require_replace(
        t,
        "#include <linux/version.h>",
        '#include <linux/version.h>\n#ifdef CONFIG_KSU_SUSFS\n#include <linux/namei.h>\n#include <linux/susfs.h>\n#include "objsec.h"\n#endif',
        "supercall/dispatch.c include",
    )
    t = require_replace(
        t,
        "\t\t\t\ton_boot_completed();",
        "\t\t\t\ton_boot_completed();\n#ifdef CONFIG_KSU_SUSFS\n\t\t\t\tsusfs_start_sdcard_monitor_fn();\n#endif",
        "supercall/dispatch.c boot_completed",
    )
    old_mark = """\tswitch (cmd.operation) {
\tcase KSU_MARK_GET: {
\t\t// Get task mark status
\t\tret = ksu_get_task_mark(cmd.pid);
\t\tif (ret < 0) {
\t\t\tpr_err("manage_mark: get failed for pid %d: %d\\n", cmd.pid, ret);
\t\t\treturn ret;
\t\t}
\t\tcmd.result = (u32)ret;
\t\tbreak;
\t}
\tcase KSU_MARK_MARK: {
\t\tif (cmd.pid == 0) {
\t\t\tksu_mark_all_process();
\t\t} else {
\t\t\tret = ksu_set_task_mark(cmd.pid, true);
\t\t\tif (ret < 0) {
\t\t\t\tpr_err("manage_mark: set_mark failed for pid %d: %d\\n", cmd.pid,
\t\t\t\t\tret);
\t\t\t\treturn ret;
\t\t\t}
\t\t}
\t\tbreak;
\t}
\tcase KSU_MARK_UNMARK: {
\t\tif (cmd.pid == 0) {
\t\t\tksu_unmark_all_process();
\t\t} else {
\t\t\tret = ksu_set_task_mark(cmd.pid, false);
\t\t\tif (ret < 0) {
\t\t\t\tpr_err("manage_mark: set_unmark failed for pid %d: %d\\n",
\t\t\t\t\tcmd.pid, ret);
\t\t\t\treturn ret;
\t\t\t}
\t\t}
\t\tbreak;
\t}
\tcase KSU_MARK_REFRESH: {
\t\tksu_mark_running_process();
\t\tpr_info("manage_mark: refreshed running processes\\n");
\t\tbreak;
\t}"""
    new_mark = """\tswitch (cmd.operation) {
\tcase KSU_MARK_GET: {
#ifndef CONFIG_KSU_SUSFS
\t\t// Get task mark status
\t\tret = ksu_get_task_mark(cmd.pid);
\t\tif (ret < 0) {
\t\t\tpr_err("manage_mark: get failed for pid %d: %d\\n", cmd.pid, ret);
\t\t\treturn ret;
\t\t}
\t\tcmd.result = (u32)ret;
#else
\t\tret = susfs_is_current_proc_umounted() ? 0 : 1;
\t\tcmd.result = (u32)ret;
#endif
\t\tbreak;
\t}
\tcase KSU_MARK_MARK: {
#ifndef CONFIG_KSU_SUSFS
\t\tif (cmd.pid == 0) {
\t\t\tksu_mark_all_process();
\t\t} else {
\t\t\tret = ksu_set_task_mark(cmd.pid, true);
\t\t\tif (ret < 0) {
\t\t\t\tpr_err("manage_mark: set_mark failed for pid %d: %d\\n", cmd.pid, ret);
\t\t\t\treturn ret;
\t\t\t}
\t\t}
#else
\t\tif (cmd.pid != 0)
\t\t\treturn 0;
#endif
\t\tbreak;
\t}
\tcase KSU_MARK_UNMARK: {
#ifndef CONFIG_KSU_SUSFS
\t\tif (cmd.pid == 0) {
\t\t\tksu_unmark_all_process();
\t\t} else {
\t\t\tret = ksu_set_task_mark(cmd.pid, false);
\t\t\tif (ret < 0) {
\t\t\t\tpr_err("manage_mark: set_unmark failed for pid %d: %d\\n", cmd.pid, ret);
\t\t\t\treturn ret;
\t\t\t}
\t\t}
#else
\t\tif (cmd.pid != 0)
\t\t\treturn 0;
#endif
\t\tbreak;
\t}
\tcase KSU_MARK_REFRESH: {
#ifndef CONFIG_KSU_SUSFS
\t\tksu_mark_running_process();
\t\tpr_info("manage_mark: refreshed running processes\\n");
#else
\t\tpr_info("susfs: cmd: KSU_MARK_REFRESH: do nothing\\n");
#endif
\t\tbreak;
\t}"""
    return require_replace(t, old_mark, new_mark, "supercall/dispatch.c manage_mark")


def patch_sulog_event_c(t: str) -> str:
    return t.replace("KERNEL_VERSION(4, 19, 0)", "KERNEL_VERSION(4, 14, 0)")


def main():
    patch_file("Kconfig", patch_kconfig)
    patch_file("Kbuild", patch_kbuild)
    patch_file("core/init.c", patch_init_c)
    patch_file("selinux/selinux.h", patch_selinux_h)
    patch_file("selinux/selinux.c", patch_selinux_c)
    patch_file("selinux/rules.c", patch_rules_c)
    patch_file("hook/setuid_hook.c", patch_setuid_hook_c)
    patch_file("supercall/supercall.c", patch_supercall_c)
    patch_file("supercall/dispatch.c", patch_dispatch_c)
    patch_file("sulog/event.c", patch_sulog_event_c)
    print("[✓] All KernelSU-Next legacy + SUSFS v2.4.0 patches applied successfully!")


if __name__ == "__main__":
    main()
