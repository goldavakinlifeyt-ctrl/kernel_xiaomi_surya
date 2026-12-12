from pathlib import Path

# 1. fs/proc/cmdline.c
p = Path("fs/proc/cmdline.c")
t = p.read_text()
if "susfs_spoof_cmdline_or_bootconfig" not in t:
    t = t.replace(
        "static int cmdline_proc_show(struct seq_file *m, void *v)\n{",
        "#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG\n"
        "extern struct static_key_false susfs_is_fake_cmdline_or_bootconfig_buffer_set;\n"
        "extern void susfs_spoof_cmdline_or_bootconfig(struct seq_file *m);\n"
        "#endif\n\n"
        "static int cmdline_proc_show(struct seq_file *m, void *v)\n{\n"
        "#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG\n"
        "\tif (static_branch_likely(&susfs_is_fake_cmdline_or_bootconfig_buffer_set)) {\n"
        "\t\tsusfs_spoof_cmdline_or_bootconfig(m);\n"
        "\t\tseq_putc(m, '\\n');\n"
        "\t\treturn 0;\n"
        "\t}\n"
        "#endif",
        1
    )
    p.write_text(t)
    print("✓ Patched fs/proc/cmdline.c")

# 2. fs/stat.c
p = Path("fs/stat.c")
t = p.read_text()
if "susfs_sus_kstat_spoof_generic_fillattr" not in t:
    t = t.replace(
        "struct inode *inode = d_backing_inode(path->dentry);",
        "struct inode *inode = d_backing_inode(path->dentry);\n"
        "#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT\n\tu32 sus_result_mask = 0;\n#endif",
        1
    )
    t = t.replace(
        "query_flags &= KSTAT_QUERY_FLAGS;",
        "query_flags &= KSTAT_QUERY_FLAGS;\n"
        "#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT\n"
        "\tif (susfs_is_current_app_uid()) {\n"
        "\t\tbool is_fuse = false;\n"
        "\t\tif (susfs_is_inode_sus_kstat(inode, &is_fuse))\n"
        "\t\t\tsus_result_mask = is_fuse ? STATX_SUS_KSTAT_FUSE : STATX_SUS_KSTAT;\n"
        "\t}\n"
        "#endif",
        1
    )
    old_getattr = (
        "\tif (inode->i_op->getattr)\n"
        "\t\treturn inode->i_op->getattr(path, stat, request_mask,\n"
        "\t\t\t\t\t    query_flags);\n\n"
        "\tgeneric_fillattr(inode, stat);"
    )
    new_getattr = (
        "\tif (inode->i_op->getattr)\n"
        "#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT\n"
        "\t{\n"
        "\t\tint err = inode->i_op->getattr(path, stat, request_mask, query_flags);\n"
        "\t\tif (!err && sus_result_mask)\n"
        "\t\t\tsusfs_sus_kstat_spoof_generic_fillattr(inode, stat, sus_result_mask);\n"
        "\t\treturn err;\n"
        "\t}\n"
        "#else\n"
        "\t\treturn inode->i_op->getattr(path, stat, request_mask, query_flags);\n"
        "#endif\n\n"
        "\tgeneric_fillattr(inode, stat);\n"
        "#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT\n"
        "\tif (sus_result_mask)\n"
        "\t\tsusfs_sus_kstat_spoof_generic_fillattr(inode, stat, sus_result_mask);\n"
        "#endif"
    )
    t = t.replace(old_getattr, new_getattr, 1)
    p.write_text(t)
    print("✓ Patched fs/stat.c")

# 3. kernel/sys.c
p = Path("kernel/sys.c")
t = p.read_text()
if "susfs_spoof_uname" not in t:
    t = t.replace(
        "SYSCALL_DEFINE1(newuname, struct new_utsname __user *, name)",
        "#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME\n"
        "extern struct static_key_false susfs_is_uname_spoof_buffer_set;\n"
        "extern void susfs_spoof_uname(struct new_utsname* tmp);\n"
        "#endif\n"
        "SYSCALL_DEFINE1(newuname, struct new_utsname __user *, name)",
        1
    )
    idx = t.find("SYSCALL_DEFINE1(newuname")
    cidx = t.find("if (copy_to_user(name, &tmp, sizeof(tmp)))", idx)
    if cidx != -1:
        inject = (
            "#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME\n"
            "\tif (static_branch_likely(&susfs_is_uname_spoof_buffer_set))\n"
            "\t\tsusfs_spoof_uname(&tmp);\n"
            "#endif\n\t"
        )
        t = t[:cidx] + inject + t[cidx:]
    p.write_text(t)
    print("✓ Patched kernel/sys.c")
