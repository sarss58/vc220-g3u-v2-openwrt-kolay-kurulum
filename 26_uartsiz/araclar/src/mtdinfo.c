/* VC220-G3u v2: SALT OKUMA hedef ve bolum denetleyici (kolay_kur_topluluk).
 * - /proc/mtd icindeki cakisan takma bolumleri (ker_rofs, ker_rofs_2) ayirir.
 * - NAND 0x120000 (mtd2 "config" + 0x80000) boot flag baytini okur.
 * - Dual-Boot (0x23E0000 -> mtd7/mtd8) ve Klasik (0x1E0000 -> mtd4/mtd5 + 0x2800000)
 *   uyumlulugunu raporlar. Cihaza HICBIR SEY yazmaz.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define BOOTFLAG_LINEAR 0x120000UL
#define SLOT0_LINEAR    0x01E0000UL
#define SLOT1_LINEAR    0x23E0000UL
#define UBI_LINEAR      0x2800000UL

struct mtd_part {
    int n;
    unsigned long off;
    unsigned long sz;
    int is_alias;
    char name[64];
};

static struct mtd_part parts[32];
static int nparts;

static int is_alias_name(const char *name)
{
    return strcmp(name, "ker_rofs") == 0 || strcmp(name, "ker_rofs_2") == 0;
}

static int load_table(void)
{
    FILE *f = fopen("/proc/mtd", "r");
    if (!f) {
        perror("/proc/mtd");
        return 1;
    }
    char line[256];
    unsigned long linear = 0;
    while (fgets(line, sizeof(line), f)) {
        int n;
        unsigned long sz, esz;
        char name[64] = {0};
        if (sscanf(line, "mtd%d: %lx %lx \"%63[^\"]\"", &n, &sz, &esz, name) < 3)
            continue;
        if (nparts >= 32)
            break;

        struct mtd_part *p = &parts[nparts++];
        p->n = n;
        p->sz = sz;
        snprintf(p->name, sizeof(p->name), "%s", name);
        p->is_alias = is_alias_name(name);

        if (strcmp(name, "ker_rofs") == 0) {
            p->off = SLOT0_LINEAR;
        } else if (strcmp(name, "ker_rofs_2") == 0) {
            p->off = SLOT1_LINEAR;
        } else {
            p->off = linear;
            linear += sz;
        }
    }
    fclose(f);
    return 0;
}

static const struct mtd_part *find_non_alias_at(unsigned long addr)
{
    for (int i = 0; i < nparts; i++) {
        if (parts[i].is_alias)
            continue;
        if (addr >= parts[i].off && addr < parts[i].off + parts[i].sz)
            return &parts[i];
    }
    return NULL;
}

static int read_at(unsigned long linear, unsigned char *buf, size_t len)
{
    const struct mtd_part *p = find_non_alias_at(linear);
    if (!p || linear + len > p->off + p->sz) {
        fprintf(stderr, "0x%lx dogrusal adresi okunamadi\n", linear);
        return 1;
    }
    char dev[64];
    snprintf(dev, sizeof(dev), "/dev/mtd%d", p->n);
    int fd = open(dev, O_RDONLY);
    if (fd < 0) {
        perror(dev);
        return 1;
    }
    if (lseek(fd, (off_t)(linear - p->off), SEEK_SET) < 0) {
        perror("lseek");
        close(fd);
        return 1;
    }
    ssize_t r = read(fd, buf, len);
    close(fd);
    if (r != (ssize_t)len) {
        fprintf(stderr, "kisa okuma\n");
        return 1;
    }
    return 0;
}

int main(void)
{
    if (load_table())
        return 1;

    printf("--- bolum tablosu ---\n");
    for (int i = 0; i < nparts; i++) {
        printf("mtd%-2d ofset=0x%-8lX boyut=0x%-8lX %s%s\n",
               parts[i].n, parts[i].off, parts[i].sz, parts[i].name,
               parts[i].is_alias ? " (takma)" : "");
    }

    unsigned char bf = 0;
    if (read_at(BOOTFLAG_LINEAR, &bf, 1))
        return 1;
    printf("\n--- boot flag (0x%lX) = 0x%02X '%c' ---\n",
           BOOTFLAG_LINEAR, bf, (bf >= 32 && bf < 127) ? bf : '.');
    if (bf == '0')
        printf("BOOT_SLOT=MASTER (0x1E0000 stok slotu)\n");
    else if (bf == '1')
        printf("BOOT_SLOT=SLAVE (0x23E0000 ikinci slot)\n");
    else
        printf("BOOT_SLOT=UNKNOWN\n");

    const struct mtd_part *p_s0 = find_non_alias_at(SLOT0_LINEAR);
    const struct mtd_part *p_s1 = find_non_alias_at(SLOT1_LINEAR);
    const struct mtd_part *p_ubi = find_non_alias_at(UBI_LINEAR);

    int dualboot_ok = (p_s1 && strcmp(p_s1->name, "kernel_2") == 0 && p_s1->off == SLOT1_LINEAR &&
                       p_ubi && strcmp(p_ubi->name, "rootfs_2") == 0 && p_ubi->sz >= 0x1000000UL);
    int klasik_ok = (p_s0 && (strcmp(p_s0->name, "kernel") == 0 || strcmp(p_s0->name, "tclinux") == 0) &&
                     p_s0->off == SLOT0_LINEAR && dualboot_ok);

    printf("\n--- hedef ozeti ---\n");
    printf("DUALBOOT_OK=%d\n", dualboot_ok);
    printf("KLASIK_OK=%d\n", klasik_ok);
    if (p_s0)
        printf("SLOT0_MTD=%d (ofset=0x%lX)\n", p_s0->n, SLOT0_LINEAR - p_s0->off);
    if (p_s1)
        printf("SLOT1_MTD=%d (ofset=0x%lX)\n", p_s1->n, SLOT1_LINEAR - p_s1->off);
    if (p_ubi)
        printf("UBI_MTD=%d (ic_ofset=0x%lX)\n", p_ubi->n, UBI_LINEAR - p_ubi->off);
    return 0;
}
