/* VC220-G3u v2: Guvenli akisli NAND yazici + birebir dogrulayici + bootflag yoneticisi.
 * Kullanim:
 *   mtdflash [--skip <bayt>] <ilk_mtd> <url> <toplam_bayt> [sha256_veya_dosya]
 *   mtdflash --mtdsize <mtd>...
 *   mtdflash --bootflag
 *   mtdflash --set-bootflag <0|1>
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <mtd/mtd-user.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#define BLK 0x20000UL
#define BOOTFLAG_MTD_IDX 2
#define BOOTFLAG_BLK_OFF 0x80000UL

static unsigned long TOTAL, DONE;

static int open_mtd(int idx, int flags, char *used_path, size_t path_sz)
{
    char dev[64];
    snprintf(dev, sizeof(dev), "/dev/mtd%d", idx);
    int fd = open(dev, flags);
    if (fd >= 0) {
        if (used_path)
            snprintf(used_path, path_sz, "%s", dev);
        return fd;
    }
    if (errno != ENOENT) {
        if (used_path)
            snprintf(used_path, path_sz, "%s", dev);
        return -1;
    }

    unsigned int maj = 90, min = (unsigned int)(idx * 2);
    char sysf[64], buf[32];
    snprintf(sysf, sizeof(sysf), "/sys/class/mtd/mtd%d/dev", idx);
    FILE *sf = fopen(sysf, "r");
    if (sf) {
        if (fgets(buf, sizeof(buf), sf)) {
            unsigned int a = 0, b = 0;
            if (sscanf(buf, "%u:%u", &a, &b) == 2) {
                maj = a;
                min = b;
            }
        }
        fclose(sf);
    }

    if (mknod(dev, S_IFCHR | 0600, makedev(maj, min)) == 0) {
        fd = open(dev, flags);
        if (fd >= 0) {
            if (used_path)
                snprintf(used_path, path_sz, "%s", dev);
            return fd;
        }
    }

    snprintf(dev, sizeof(dev), "/tmp/.kk_mtd%d", idx);
    unlink(dev);
    if (mknod(dev, S_IFCHR | 0600, makedev(maj, min)) == 0) {
        fd = open(dev, flags);
        if (used_path)
            snprintf(used_path, path_sz, "%s", dev);
        return fd;
    }
    if (used_path)
        snprintf(used_path, path_sz, "/dev/mtd%d", idx);
    return -1;
}

static int have_cmd(const char *c)
{
    char b[64];
    snprintf(b, sizeof(b), "command -v %s >/dev/null 2>&1", c);
    return system(b) == 0;
}

static void dl_cmd(char *out, size_t n, const char *url)
{
    if (have_cmd("curl"))
        snprintf(out, n, "curl -s -f --connect-timeout 10 -H \"Expect:\" \"%s\"", url);
    else
        snprintf(out, n, "wget -q -O - \"%s\" 2>/dev/null", url);
}

static void hash_cmd(char *out, size_t n, const char *url)
{
    char d[896];
    dl_cmd(d, sizeof(d), url);
    if (have_cmd("openssl"))
        snprintf(out, n, "%s | openssl dgst -sha256 2>/dev/null", d);
    else
        snprintf(out, n, "%s | sha256sum", d);
}

static int read_bootflag(unsigned char *out_bf)
{
    char path[64];
    int fd = open_mtd(BOOTFLAG_MTD_IDX, O_RDONLY, path, sizeof(path));
    if (fd < 0) {
        perror(path);
        return 1;
    }
    if (lseek(fd, BOOTFLAG_BLK_OFF, SEEK_SET) < 0) {
        perror("lseek");
        close(fd);
        return 1;
    }
    unsigned char bf = 0;
    ssize_t r = read(fd, &bf, 1);
    close(fd);
    if (r != 1) {
        fprintf(stderr, "HATA: bootflag okunamadi\n");
        return 1;
    }
    *out_bf = bf;
    return 0;
}

static int set_bootflag(unsigned char target)
{
    if (target != '0' && target != '1') {
        fprintf(stderr, "HATA: gecersiz bootflag '%c'\n", target);
        return 2;
    }

    char path[64];
    int fd = open_mtd(BOOTFLAG_MTD_IDX, O_RDWR, path, sizeof(path));
    if (fd < 0) {
        perror(path);
        return 1;
    }

    mtd_info_t mi;
    if (ioctl(fd, MEMGETINFO, &mi) < 0) {
        perror("MEMGETINFO");
        close(fd);
        return 1;
    }
    if (mi.erasesize != BLK || mi.size < BOOTFLAG_BLK_OFF + BLK) {
        fprintf(stderr, "HATA: mtd2 boyutu/silme blogu uyusmuyor (size=0x%x erasesize=0x%x)\n",
                mi.size, mi.erasesize);
        close(fd);
        return 1;
    }

    unsigned char *blk = malloc(BLK);
    unsigned char *chk = malloc(BLK);
    if (!blk || !chk) {
        perror("malloc");
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }

    if (lseek(fd, BOOTFLAG_BLK_OFF, SEEK_SET) < 0 || read(fd, blk, BLK) != (ssize_t)BLK) {
        perror("read bootflag block");
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }

    if (blk[0] != '0' && blk[0] != '1') {
        fprintf(stderr, "HATA: beklenmeyen bootflag degeri 0x%02x (islem iptal)\n", blk[0]);
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }

    if (blk[0] == target) {
        printf("Bootflag zaten '%c' (degisiklik gerekmedi)\n", target);
        free(blk);
        free(chk);
        close(fd);
        return 0;
    }

    blk[0] = target;

    struct erase_info_user e;
    e.start = BOOTFLAG_BLK_OFF;
    e.length = BLK;
    if (ioctl(fd, MEMERASE, &e) < 0) {
        perror("MEMERASE bootflag");
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }

    if (lseek(fd, BOOTFLAG_BLK_OFF, SEEK_SET) < 0 || write(fd, blk, BLK) != (ssize_t)BLK) {
        perror("write bootflag");
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }

    if (lseek(fd, BOOTFLAG_BLK_OFF, SEEK_SET) < 0 || read(fd, chk, BLK) != (ssize_t)BLK) {
        perror("verify bootflag");
        free(blk);
        free(chk);
        close(fd);
        return 1;
    }
    close(fd);

    int diff = memcmp(blk, chk, BLK);
    free(blk);
    free(chk);
    if (diff != 0) {
        fprintf(stderr, "HATA: bootflag geri okuma dogrulamasi basarisiz!\n");
        return 1;
    }

    printf("Bootflag '%c' olarak yazildi ve birebir dogrulandi.\n", target);
    return 0;
}

static int write_part(int idx, FILE *in, unsigned long part, unsigned long skip)
{
    char path[64];
    int fd = open_mtd(idx, O_RDWR, path, sizeof(path));
    if (fd < 0) {
        fprintf(stderr, "HATA %s: %s\n", path, strerror(errno));
        return 1;
    }
    mtd_info_t mi;
    if (ioctl(fd, MEMGETINFO, &mi) < 0) {
        perror("MEMGETINFO");
        close(fd);
        return 1;
    }
    if (mi.erasesize != BLK) {
        fprintf(stderr, "HATA silme boyu 0x%x\n", mi.erasesize);
        close(fd);
        return 1;
    }
    if (skip >= mi.size || (skip % BLK) != 0) {
        fprintf(stderr, "HATA gecersiz ofset 0x%lx (mtd size 0x%x)\n", skip, mi.size);
        close(fd);
        return 1;
    }

    unsigned long cap = mi.size - skip;
    if (part > cap)
        part = cap;

    for (unsigned long o = skip; o < skip + part; o += BLK) {
        struct erase_info_user e;
        e.start = o;
        e.length = BLK;
        if (ioctl(fd, MEMERASE, &e) < 0) {
            fprintf(stderr, "\nsil %s@0x%lx: %s\n", path, o, strerror(errno));
            close(fd);
            return 1;
        }
    }
    fprintf(stderr, "%s: 0x%lx silindi (ofset 0x%lx)\n", path, part, skip);

    unsigned char *buf = malloc(BLK);
    if (!buf) {
        perror("malloc");
        close(fd);
        return 1;
    }
    unsigned long o = skip;
    while (o < skip + part) {
        size_t n = (skip + part - o < BLK) ? (skip + part - o) : BLK;
        size_t got = fread(buf, 1, n, in);
        if (got != n) {
            fprintf(stderr, "\nHATA akis %zu/%zu\n", got, n);
            free(buf);
            close(fd);
            return 1;
        }
        if (lseek(fd, (off_t)o, SEEK_SET) < 0) {
            perror("lseek");
            free(buf);
            close(fd);
            return 1;
        }
        ssize_t w = write(fd, buf, n);
        if (w != (ssize_t)n) {
            fprintf(stderr, "\nyaz %s@0x%lx: %s\n", path, o, w < 0 ? strerror(errno) : "eksik");
            free(buf);
            close(fd);
            return 1;
        }
        o += n;
        DONE += n;
        fprintf(stderr, "\r  %lu/%lu (%lu%%)  ", DONE, TOTAL, DONE * 100 / TOTAL);
    }
    free(buf);
    close(fd);
    fprintf(stderr, "\n");
    return 0;
}

int main(int argc, char **argv)
{
    if (argc >= 2 && strcmp(argv[1], "--bootflag") == 0) {
        unsigned char bf = 0;
        if (read_bootflag(&bf))
            return 1;
        printf("BOOTFLAG=%c (0x%02x)\n", (bf >= 32 && bf < 127) ? bf : '.', bf);
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "--set-bootflag") == 0) {
        return set_bootflag((unsigned char)argv[2][0]);
    }
    if (argc >= 3 && strcmp(argv[1], "--mtdsize") == 0) {
        for (int i = 2; i < argc; i++) {
            int idx = atoi(argv[i]);
            char path[64];
            int fd = open_mtd(idx, O_RDONLY, path, sizeof(path));
            if (fd < 0) {
                printf("/dev/mtd%d YOK\n", idx);
                continue;
            }
            mtd_info_t mi;
            if (ioctl(fd, MEMGETINFO, &mi)) {
                printf("%s ioctl HATA\n", path);
                close(fd);
                continue;
            }
            printf("%s 0x%x %u\n", path, mi.size, mi.size);
            close(fd);
        }
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "--mknod") == 0) {
        int idx = atoi(argv[2]);
        char path[64];
        int fd = open_mtd(idx, O_RDONLY, path, sizeof(path));
        if (fd < 0) {
            fprintf(stderr, "HATA mtd%d acilamadi: %s\n", idx, strerror(errno));
            return 1;
        }
        close(fd);
        printf("%s\n", path);
        return 0;
    }

    int argi = 1;
    unsigned long skip_first = 0;
    if (argi + 1 < argc && strcmp(argv[argi], "--skip") == 0) {
        skip_first = strtoul(argv[argi + 1], NULL, 0);
        argi += 2;
    }

    if (argc - argi < 3) {
        fprintf(stderr, "kullanim: %s [--skip <ofset>] <ilk_mtd> <url> <bayt> [sha256]\n", argv[0]);
        return 2;
    }

    int first = atoi(argv[argi]);
    if (first < 0) {
        fprintf(stderr, "HATA: acik mtd indeksi verin (ornek: 7 veya 4)\n");
        return 2;
    }
    const char *url = argv[argi + 1];
    TOTAL = strtoul(argv[argi + 2], NULL, 0);
    const char *want = (argc - argi > 3) ? argv[argi + 3] : NULL;
    char wantbuf[128] = {0};

    if (want && want[0] == '/') {
        FILE *hf = fopen(want, "r");
        if (!hf) {
            fprintf(stderr, "HATA hash dosyasi: %s\n", want);
            return 1;
        }
        if (!fgets(wantbuf, sizeof(wantbuf), hf)) {
            fclose(hf);
            fprintf(stderr, "HATA hash bos\n");
            return 1;
        }
        fclose(hf);
        wantbuf[strcspn(wantbuf, "\r\n ")] = 0;
        want = wantbuf;
    }

    if (want) {
        fprintf(stderr, "1) sha256 dogrulama...\n");
        char cmd[1024];
        hash_cmd(cmd, sizeof(cmd), url);
        FILE *p = popen(cmd, "r");
        if (!p) {
            perror("popen");
            return 1;
        }
        char line[512] = {0};
        if (!fgets(line, sizeof(line), p)) {
            fprintf(stderr, "HATA indirilemedi\n");
            pclose(p);
            return 1;
        }
        pclose(p);
        char *h = strstr(line, "= ");
        if (h)
            h += 2;
        else
            h = line;
        h[strcspn(h, "\r\n ")] = 0;
        fprintf(stderr, "   bulunan : %s\n   beklenen: %s\n", h, want);
        if (strcasecmp(h, want) != 0) {
            fprintf(stderr, "HATA sha256 ESLESMIYOR - NAND'a dokunulmadi\n");
            return 1;
        }
        fprintf(stderr, "   DOGRU\n");
    }

    fprintf(stderr, "2) yazma...\n");
    char cmd[1024];
    dl_cmd(cmd, sizeof(cmd), url);
    FILE *in = popen(cmd, "r");
    if (!in) {
        perror("popen2");
        return 1;
    }

    int idx = first;
    while (DONE < TOTAL) {
        char path[64];
        int fd = open_mtd(idx, O_RDONLY, path, sizeof(path));
        if (fd < 0) {
            fprintf(stderr, "HATA %s: %s\n", path, strerror(errno));
            pclose(in);
            return 1;
        }
        mtd_info_t mi;
        ioctl(fd, MEMGETINFO, &mi);
        close(fd);
        unsigned long sk = (idx == first) ? skip_first : 0;
        if (sk >= mi.size) {
            fprintf(stderr, "HATA ofset sinir disi\n");
            pclose(in);
            return 1;
        }
        unsigned long avail = mi.size - sk;
        unsigned long part = (avail > TOTAL - DONE) ? (TOTAL - DONE) : avail;
        if (write_part(idx, in, part, sk)) {
            pclose(in);
            return 1;
        }
        idx++;
    }
    pclose(in);

    fprintf(stderr, "\n3) geri okuma dogrulamasi...\n");
    char cmd2[1024];
    dl_cmd(cmd2, sizeof(cmd2), url);
    FILE *ref = popen(cmd2, "r");
    if (!ref) {
        perror("popen3");
        return 1;
    }

    unsigned long rd = 0;
    idx = first;
    unsigned char *a = malloc(BLK), *b = malloc(BLK);
    while (rd < TOTAL) {
        char path[64];
        int fd = open_mtd(idx, O_RDONLY, path, sizeof(path));
        if (fd < 0) {
            fprintf(stderr, "HATA %s: %s\n", path, strerror(errno));
            pclose(ref);
            return 1;
        }
        mtd_info_t mi;
        ioctl(fd, MEMGETINFO, &mi);
        close(fd);
        unsigned long skip = (idx == first) ? skip_first : 0;
        unsigned long avail = mi.size - skip;
        unsigned long part = (avail > TOTAL - rd) ? (TOTAL - rd) : avail;
        unsigned long o = skip;
        while (o < skip + part) {
            size_t n = (skip + part - o < BLK) ? (skip + part - o) : BLK;
            if (fread(a, 1, n, ref) != n) {
                fprintf(stderr, "\nHATA referans akis\n");
                pclose(ref);
                return 1;
            }
            fd = open_mtd(idx, O_RDONLY, path, sizeof(path));
            if (fd < 0) {
                perror("open-rd");
                pclose(ref);
                return 1;
            }
            if (lseek(fd, (off_t)o, SEEK_SET) < 0) {
                perror("lseek-rd");
                close(fd);
                pclose(ref);
                return 1;
            }
            ssize_t r = read(fd, b, n);
            close(fd);
            if (r != (ssize_t)n || memcmp(a, b, n) != 0) {
                fprintf(stderr, "\nFARK! %s @0x%lx\n", path, o);
                free(a);
                free(b);
                pclose(ref);
                return 1;
            }
            o += n;
            rd += n;
            fprintf(stderr, "\r  %lu/%lu dogrulandi  ", rd, TOTAL);
        }
        idx++;
    }
    pclose(ref);
    free(a);
    free(b);
    fprintf(stderr, "\n\nTAMAM: %lu bayt yazildi ve BIREBIR dogrulandi\n", TOTAL);
    return 0;
}
