vc220_ubi_peb_count() {
	local img="$1"
	local peb=0 off hdr
	# Strip trailing UBI EOF-marker PEBs (ubinize -E 5) so ubiformat + reboot does not wipe rootfs_data
	while true; do
		off=$((4325376 + peb * 131072))
		hdr=$(hexdump -s "$off" -n 8 -v -e '1/1 "%02x"' "$img" 2>/dev/null)
		case "$hdr" in
		55424923*) ;;
		*) break ;;
		esac
		case "$hdr" in
		55424923??454f46) break ;;
		esac
		peb=$((peb + 1))
	done
	echo "$peb"
}

vc220_ubi_cat() {
	if [ "${VC220_UBI_PEBS:-0}" -gt 0 ] 2>/dev/null; then
		dd bs=131072 skip=33 count="$VC220_UBI_PEBS" 2>/dev/null
	else
		dd bs=4096 skip=1056 2>/dev/null
	fi
}

vc220_is_raw_image() {
	local hdr ubi_hdr
	hdr=$(dd if="$1" bs=4 count=1 2>/dev/null | hexdump -v -e '1/1 "%02x"')
	[ "$hdr" = "03000003" ] || return 1
	ubi_hdr=$(dd if="$1" bs=4096 skip=1056 count=1 2>/dev/null | dd bs=4 count=1 2>/dev/null | hexdump -v -e '1/1 "%02x"')
	[ "$ubi_hdr" = "55424923" ]
}

vc220_active_kern_part() {
	local idx cfg_mtd flag
	idx=$(find_mtd_index "config")
	if [ -n "$idx" ] && [ -r "/dev/mtd${idx}" ]; then
		cfg_mtd="/dev/mtd${idx}"
	else
		cfg_mtd=$(find_mtd_part "config")
	fi
	if [ -n "$cfg_mtd" ]; then
		flag=$(dd if="$cfg_mtd" bs=1 skip=524288 count=1 2>/dev/null | hexdump -v -e '1/1 "%02x"')
		if [ "$flag" = "30" ]; then
			echo "tclinux"
			return
		fi
	fi
	echo "tclinux_2"
}

vc220_mtd_is_writable() {
	local idx flags
	idx=$(find_mtd_index "$1")
	[ -n "$idx" ] || return 1
	[ -r "/sys/class/mtd/mtd${idx}/flags" ] || return 1
	flags=$(cat "/sys/class/mtd/mtd${idx}/flags" 2>/dev/null)
	[ -n "$flags" ] && [ $((flags & 0x400)) -ne 0 ]
}

vc220_set_bootflag_1() {
	local idx cfg_mtd blk_sz=131072 old_flag want_md5 got_md5
	idx=$(find_mtd_index "config")
	[ -n "$idx" ] || return 1
	cfg_mtd="/dev/mtd${idx}"
	[ -c "$cfg_mtd" ] || return 1
	command -v flash_erase >/dev/null 2>&1 || return 1
	command -v nandwrite >/dev/null 2>&1 || return 1

	dd if="$cfg_mtd" bs="$blk_sz" skip=4 count=1 of=/tmp/vc220_bf_old.bin 2>/dev/null || return 1
	[ "$(wc -c < /tmp/vc220_bf_old.bin 2>/dev/null)" -eq "$blk_sz" ] || {
		rm -f /tmp/vc220_bf_old.bin
		return 1
	}

	old_flag=$(dd if=/tmp/vc220_bf_old.bin bs=1 count=1 2>/dev/null | hexdump -v -e '1/1 "%02x"')
	if [ "$old_flag" = "31" ]; then
		rm -f /tmp/vc220_bf_old.bin
		return 0
	fi
	[ "$old_flag" = "30" ] || {
		rm -f /tmp/vc220_bf_old.bin
		return 1
	}

	printf '1' > /tmp/vc220_bf_new.bin || return 1
	dd if=/tmp/vc220_bf_old.bin bs=1 skip=1 >> /tmp/vc220_bf_new.bin 2>/dev/null || {
		rm -f /tmp/vc220_bf_old.bin /tmp/vc220_bf_new.bin
		return 1
	}
	[ "$(wc -c < /tmp/vc220_bf_new.bin 2>/dev/null)" -eq "$blk_sz" ] || {
		rm -f /tmp/vc220_bf_old.bin /tmp/vc220_bf_new.bin
		return 1
	}

	flash_erase "$cfg_mtd" 524288 1 >/dev/null || {
		rm -f /tmp/vc220_bf_old.bin /tmp/vc220_bf_new.bin
		return 1
	}
	nandwrite -p -s 524288 "$cfg_mtd" /tmp/vc220_bf_new.bin >/dev/null || {
		rm -f /tmp/vc220_bf_old.bin /tmp/vc220_bf_new.bin
		return 1
	}
	sync
	want_md5=$(md5sum /tmp/vc220_bf_new.bin | awk '{print $1}')
	got_md5=$(dd if="$cfg_mtd" bs="$blk_sz" skip=4 count=1 2>/dev/null | md5sum | awk '{print $1}')
	rm -f /tmp/vc220_bf_old.bin /tmp/vc220_bf_new.bin
	[ -n "$want_md5" ] && [ "$want_md5" = "$got_md5" ] || return 1
	echo "boot_flag migrated 0 -> 1"
	return 0
}

vc220_refresh_ubi_nodes() {
	local ubidev="$1"
	local dir
	rm -f "/dev/$ubidev" "/dev/${ubidev}"_*
	for dir in "/sys/class/ubi/$ubidev" "/sys/class/ubi/${ubidev}"_*; do
		[ -d "$dir" ] && [ -r "$dir/dev" ] && ubi_mknod "$dir"
	done
}

vc220_restore_config() {
	local conf_tar="/tmp/sysupgrade.tgz"
	local ubidev ubivol

	if [ -n "$UPGRADE_BACKUP" ] && [ -f "$UPGRADE_BACKUP" ] && [ ! -f "$conf_tar" ]; then
		cp -f "$UPGRADE_BACKUP" "$conf_tar" 2>/dev/null || true
	fi
	[ -f "$conf_tar" ] || return 0

	ubidev=$(nand_find_ubi "$CI_UBIPART")
	[ -n "$ubidev" ] || return 1

	vc220_refresh_ubi_nodes "$ubidev"
	ubivol=$(nand_find_volume "$ubidev" rootfs_data)
	if [ -z "$ubivol" ]; then
		ubimkvol "/dev/$ubidev" -N rootfs_data -m 2>/dev/null || return 1
		vc220_refresh_ubi_nodes "$ubidev"
		ubivol=$(nand_find_volume "$ubidev" rootfs_data)
	fi
	[ -n "$ubivol" ] || return 1

	mkdir -p /tmp/new_root
	if mount -t ubifs "/dev/$ubivol" /tmp/new_root || mount -t ubifs "${ubidev}:rootfs_data" /tmp/new_root; then
		if cp -f "$conf_tar" "/tmp/new_root/${BACKUP_FILE:-sysupgrade.tgz}"; then
			sync
			if umount /tmp/new_root; then
				rmdir /tmp/new_root 2>/dev/null || true
				rm -f "$conf_tar"
				echo "vc220 configuration saved"
				return 0
			fi
		fi
		umount /tmp/new_root 2>/dev/null || true
	fi
	rmdir /tmp/new_root 2>/dev/null || true
	return 1
}

platform_check_image() {
	local board=$(board_name)

	case "$board" in
	chinamobile,gs3101)
		return 0
		;;
	tplink,vc220-g3u-v2)
		vc220_is_raw_image "$1" && return 0
		nand_do_platform_check "$board" "$1"
		return $?
		;;
	esac

	return 1
}

platform_do_upgrade() {
	local board=$(board_name)

	case "$board" in
	chinamobile,gs3101)
		CI_KERNPART="tclinux_kernel"
		nand_do_upgrade "$1"
		;;
	tplink,vc220-g3u-v2)
		CI_UBIPART="ubi"
		if vc220_is_raw_image "$1"; then
			local kern_part=$(vc220_active_kern_part)
			local need_bootflag_1=0
			if [ "$kern_part" = "tclinux" ] && ! vc220_mtd_is_writable "tclinux"; then
				if vc220_mtd_is_writable "tclinux_2" && vc220_mtd_is_writable "config"; then
					echo "tclinux is read-only (Klasik boot_flag=0); migrating kernel to tclinux_2 and boot_flag to 1..."
					kern_part="tclinux_2"
					need_bootflag_1=1
				else
					echo "tclinux is read-only and fallback tclinux_2/config is not writable"
					nand_do_upgrade_failed
				fi
			fi
			VC220_UBI_PEBS=$(vc220_ubi_peb_count "$1")
			export VC220_UBI_PEBS
			echo "Upgrading kernel on $kern_part (0x420000 bytes, UBI PEBs=${VC220_UBI_PEBS:-all})..."
			if ! dd if="$1" bs=4096 count=1056 2>/dev/null | mtd write - "$kern_part"; then
				echo "Kernel flash failed on $kern_part"
				nand_do_upgrade_failed
			fi
			sync
			# Wait briefly for lazy-unmounted /rom and /overlay refs to drop before ubiblock -r
			sleep 2
			umount -f /dev/ubiblock0_0 2>/dev/null || true
			umount -f /dev/ubi0_1 2>/dev/null || true
			local utry=0
			while [ -e /dev/ubiblock0_0 ] && [ "$utry" -lt 10 ]; do
				ubiblock -r /dev/ubi0_0 2>/dev/null && break
				sleep 1
				utry=$((utry + 1))
			done
			if nand_do_flash_file "$1" "vc220_ubi_cat"; then
				vc220_restore_config || true
				if [ "$need_bootflag_1" -eq 1 ]; then
					vc220_set_bootflag_1 || nand_do_upgrade_failed
				fi
				nand_do_upgrade_success
			fi
			nand_do_upgrade_failed
		else
			CI_KERNPART="none"
			nand_do_upgrade "$1"
		fi
		;;
	esac
}
