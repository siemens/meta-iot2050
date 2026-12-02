// SPDX-License-Identifier: GPL-2.0
/*
 * IOT2050 SPI-NOR Flash WPS Write Protection Control Module
 *
 * Exposes Winbond SPI-NOR WPS (SR3 bit 2) and individual/global block lock
 * controls via sysfs using spi_mem_exec_op() so it works cleanly on Cadence
 * OSPI (spi-mem only) controllers without unbinding spi-nor.
 *
 * Sysfs directory: /sys/kernel/iot2050_flash_wp/
 *   wps           (RW, 0|1)           : SR3 bit 2 (Write Protect Selection)
 *   block_locked  (RO, "<off> <len>") : Locked ranges in WPS=1 mode (0x3d)
 *   block_lock    (WO, "<off> <len>") : Lock range in WPS=1 mode (0x36)
 *   block_unlock  (WO, "<off> <len>") : Unlock range in WPS=1 mode (0x39)
 *   global_lock   (WO, 1)             : Global block lock in WPS=1 mode (0x7e)
 */

#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt

#include <linux/align.h>
#include <linux/bits.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/errno.h>
#include <linux/init.h>
#include <linux/jiffies.h>
#include <linux/kobject.h>
#include <linux/lockdep.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/spi/spi.h>
#include <linux/spi/spi-mem.h>
#include <linux/string.h>
#include <linux/sysfs.h>

#define DRV_NAME		"iot2050_flash_wp"
#define OSPI0_DEV_NAME		"47040000.spi"

#define WINBOND_MFR_ID		0xef

#define OPCODE_RDSR1		0x05
#define OPCODE_WREN		0x06
#define OPCODE_WRSR3		0x11
#define OPCODE_RDSR3		0x15
#define OPCODE_IND_LOCK		0x36
#define OPCODE_IND_UNLOCK	0x39
#define OPCODE_READ_LOCK	0x3d
#define OPCODE_GLOBAL_LOCK	0x7e
#define OPCODE_RDID		0x9f

#define SR1_WIP			BIT(0)
#define SR3_WPS			BIT(2)

#define FLASH_SECTOR_SIZE	0x1000U		/* 4 KB (bottom/top 64 KB blocks) */
#define FLASH_BLOCK_SIZE	0x10000U	/* 64 KB */
#define FLASH_MAX_3B_SIZE	0x1000000U	/* 16 MB (3-byte address limit) */
#define FLASH_READY_TIMEOUT_MS	500
#define DMA_BUF_SIZE		8

static char *spi_dev = "";
module_param(spi_dev, charp, 0444);
MODULE_PARM_DESC(spi_dev, "Optional SPI device name (e.g. spi0.0); default auto-detects OSPI0 CS0");

static bool force;
module_param(force, bool, 0444);
MODULE_PARM_DESC(force, "Allow non-Winbond flash chips (default: false)");

struct iot2050_flash_wp {
	struct mutex lock;
	struct spi_device *spi;
	struct kobject *kobj;
	u8 *dma_buf;
	u32 flash_size;
};

static struct iot2050_flash_wp wp_ctx = {
	.lock = __MUTEX_INITIALIZER(wp_ctx.lock),
};

/* ---------- Low-level SPI-MEM primitives (caller holds wp_ctx.lock) ---------- */

static int flash_exec_op_locked(const struct spi_mem_op *op)
{
	struct spi_mem mem = { .spi = wp_ctx.spi };

	lockdep_assert_held(&wp_ctx.lock);
	return spi_mem_exec_op(&mem, op);
}

static int flash_read_id_locked(u8 id[3])
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(OPCODE_RDID, 1),
		SPI_MEM_OP_NO_ADDR,
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_DATA_IN(3, wp_ctx.dma_buf, 1));
	int ret;

	ret = flash_exec_op_locked(&op);
	if (ret)
		return ret;

	memcpy(id, wp_ctx.dma_buf, 3);
	return 0;
}

static int flash_read_reg_locked(u8 opcode, u8 *val)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(opcode, 1),
		SPI_MEM_OP_NO_ADDR,
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_DATA_IN(1, wp_ctx.dma_buf, 1));
	int ret;

	ret = flash_exec_op_locked(&op);
	if (ret)
		return ret;

	*val = wp_ctx.dma_buf[0];
	return 0;
}

static int flash_write_enable_locked(void)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(OPCODE_WREN, 1),
		SPI_MEM_OP_NO_ADDR,
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_NO_DATA);

	return flash_exec_op_locked(&op);
}

static int flash_wait_ready_locked(unsigned long timeout_ms)
{
	unsigned long deadline = jiffies + msecs_to_jiffies(timeout_ms);
	u8 sr1;
	int ret;

	for (;;) {
		ret = flash_read_reg_locked(OPCODE_RDSR1, &sr1);
		if (ret)
			return ret;

		if (!(sr1 & SR1_WIP))
			return 0;

		if (time_after(jiffies, deadline))
			return -ETIMEDOUT;

		usleep_range(500, 1000);
	}
}

static int flash_write_sr3_locked(u8 val, u8 verify_mask)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(OPCODE_WRSR3, 1),
		SPI_MEM_OP_NO_ADDR,
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_DATA_OUT(1, wp_ctx.dma_buf, 1));
	u8 readback;
	int ret;

	ret = flash_wait_ready_locked(FLASH_READY_TIMEOUT_MS);
	if (ret)
		return ret;

	ret = flash_write_enable_locked();
	if (ret)
		return ret;

	wp_ctx.dma_buf[0] = val;
	ret = flash_exec_op_locked(&op);
	if (ret)
		return ret;

	ret = flash_wait_ready_locked(FLASH_READY_TIMEOUT_MS);
	if (ret)
		return ret;

	ret = flash_read_reg_locked(OPCODE_RDSR3, &readback);
	if (ret)
		return ret;

	if ((readback & verify_mask) != (val & verify_mask)) {
		pr_err("SR3 write blocked (wrote 0x%02x, read 0x%02x)\n",
		       val, readback);
		return -EACCES;
	}

	return 0;
}

/* ---------- WPS=1 individual and global block lock helpers ---------- */

static u32 flash_lock_step(u32 addr)
{
	/*
	 * On Winbond W25Qxx devices with WPS=1, the bottom 64 KB block
	 * (0x000000..0x00ffff) and top 64 KB block (flash_size-0x10000..end)
	 * have 16 individual 4 KB sector lock bits; middle blocks have one
	 * lock bit per 64 KB block.
	 */
	if (addr < FLASH_BLOCK_SIZE || addr >= wp_ctx.flash_size - FLASH_BLOCK_SIZE)
		return FLASH_SECTOR_SIZE;

	return FLASH_BLOCK_SIZE;
}

static int flash_require_wps_locked(void)
{
	u8 sr3;
	int ret;

	ret = flash_read_reg_locked(OPCODE_RDSR3, &sr3);
	if (ret)
		return ret;

	if (!(sr3 & SR3_WPS)) {
		pr_err("individual/global block lock requires WPS=1\n");
		return -EINVAL;
	}

	return 0;
}

static int flash_read_block_lock_locked(u32 addr, u8 *locked)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(OPCODE_READ_LOCK, 1),
		SPI_MEM_OP_ADDR(3, addr, 1),
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_DATA_IN(1, wp_ctx.dma_buf, 1));
	int ret;

	ret = flash_exec_op_locked(&op);
	if (ret)
		return ret;

	*locked = wp_ctx.dma_buf[0] & BIT(0);
	return 0;
}

static int flash_set_block_lock_locked(u32 addr, bool lock)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(lock ? OPCODE_IND_LOCK : OPCODE_IND_UNLOCK, 1),
		SPI_MEM_OP_ADDR(3, addr, 1),
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_NO_DATA);
	u8 state;
	int ret;

	ret = flash_write_enable_locked();
	if (ret)
		return ret;

	ret = flash_exec_op_locked(&op);
	if (ret)
		return ret;

	ret = flash_read_block_lock_locked(addr, &state);
	if (ret)
		return ret;

	if (state != (lock ? 1 : 0)) {
		pr_err("block %s verify failed at 0x%06x (state=%u)\n",
		       lock ? "lock" : "unlock", addr, state);
		return -EIO;
	}

	return 0;
}

static int flash_set_range_lock_locked(u32 offset, u32 len, bool lock)
{
	u32 addr, end, step;
	int ret;

	if (!wp_ctx.flash_size || len == 0 ||
	    offset >= wp_ctx.flash_size || len > wp_ctx.flash_size - offset)
		return -EINVAL;

	end = offset + len;
	if (!IS_ALIGNED(offset, flash_lock_step(offset)) ||
	    !IS_ALIGNED(end, flash_lock_step(end - 1)))
		return -EINVAL;

	ret = flash_require_wps_locked();
	if (ret)
		return ret;

	ret = flash_wait_ready_locked(FLASH_READY_TIMEOUT_MS);
	if (ret)
		return ret;

	for (addr = offset; addr < end; addr += step) {
		step = flash_lock_step(addr);
		ret = flash_set_block_lock_locked(addr, lock);
		if (ret)
			return ret;
	}

	return 0;
}

static int flash_global_lock_locked(void)
{
	struct spi_mem_op op = SPI_MEM_OP(
		SPI_MEM_OP_CMD(OPCODE_GLOBAL_LOCK, 1),
		SPI_MEM_OP_NO_ADDR,
		SPI_MEM_OP_NO_DUMMY,
		SPI_MEM_OP_NO_DATA);
	int ret;

	ret = flash_require_wps_locked();
	if (ret)
		return ret;

	ret = flash_wait_ready_locked(FLASH_READY_TIMEOUT_MS);
	if (ret)
		return ret;

	ret = flash_write_enable_locked();
	if (ret)
		return ret;

	return flash_exec_op_locked(&op);
}

/* ---------- Sysfs interface (/sys/kernel/iot2050_flash_wp/) ---------- */

/* Parse strictly two whitespace-separated u32 tokens: "<offset> <len>". */
static int parse_range_args(const char *buf, size_t count, u32 *offset, u32 *len)
{
	char tmp[64];
	char *p, *tok1, *tok2;
	int ret;

	if (count >= sizeof(tmp))
		return -EINVAL;

	memcpy(tmp, buf, count);
	tmp[count] = '\0';
	p = strim(tmp);

	tok1 = strsep(&p, " \t");
	if (!tok1 || !p)
		return -EINVAL;

	p = skip_spaces(p);
	tok2 = strsep(&p, " \t");
	if (!tok2 || *tok2 == '\0')
		return -EINVAL;

	if (p && *skip_spaces(p) != '\0')
		return -EINVAL;

	ret = kstrtou32(tok1, 0, offset);
	if (ret)
		return ret;

	return kstrtou32(tok2, 0, len);
}

static int emit_locked_range(char *buf, int *len, u32 start, u32 end)
{
	if (*len >= PAGE_SIZE - 32)
		return -EOVERFLOW;

	*len += sysfs_emit_at(buf, *len, "0x%x 0x%x\n", start, end - start);
	return 0;
}

static ssize_t wps_show(struct kobject *kobj, struct kobj_attribute *attr, char *buf)
{
	u8 sr3;
	int ret;

	mutex_lock(&wp_ctx.lock);
	ret = flash_read_reg_locked(OPCODE_RDSR3, &sr3);
	mutex_unlock(&wp_ctx.lock);
	if (ret)
		return ret;

	return sysfs_emit(buf, "%u\n", !!(sr3 & SR3_WPS));
}

static ssize_t wps_store(struct kobject *kobj, struct kobj_attribute *attr,
			 const char *buf, size_t count)
{
	u8 val, sr3, new_sr3;
	int ret;

	ret = kstrtou8(buf, 0, &val);
	if (ret || val > 1)
		return -EINVAL;

	mutex_lock(&wp_ctx.lock);
	ret = flash_read_reg_locked(OPCODE_RDSR3, &sr3);
	if (ret)
		goto out;

	new_sr3 = val ? (sr3 | SR3_WPS) : (sr3 & ~SR3_WPS);
	if (new_sr3 != sr3)
		ret = flash_write_sr3_locked(new_sr3, SR3_WPS);
out:
	mutex_unlock(&wp_ctx.lock);
	return ret ? ret : count;
}

static ssize_t block_locked_show(struct kobject *kobj,
				 struct kobj_attribute *attr, char *buf)
{
	u32 addr, step, range_start = 0;
	bool in_range = false;
	u8 sr3, state;
	int len = 0;
	int ret;

	mutex_lock(&wp_ctx.lock);
	ret = flash_read_reg_locked(OPCODE_RDSR3, &sr3);
	if (ret || !(sr3 & SR3_WPS))
		goto out;

	for (addr = 0; addr < wp_ctx.flash_size; addr += step) {
		step = flash_lock_step(addr);
		ret = flash_read_block_lock_locked(addr, &state);
		if (ret)
			goto out;

		if (state) {
			if (!in_range) {
				range_start = addr;
				in_range = true;
			}
		} else if (in_range) {
			ret = emit_locked_range(buf, &len, range_start, addr);
			if (ret)
				goto out;
			in_range = false;
		}
	}

	if (in_range)
		ret = emit_locked_range(buf, &len, range_start, wp_ctx.flash_size);

out:
	mutex_unlock(&wp_ctx.lock);
	return ret ? ret : len;
}

static ssize_t block_range_store(const char *buf, size_t count, bool lock)
{
	u32 offset, len;
	int ret;

	ret = parse_range_args(buf, count, &offset, &len);
	if (ret)
		return ret;

	mutex_lock(&wp_ctx.lock);
	ret = flash_set_range_lock_locked(offset, len, lock);
	mutex_unlock(&wp_ctx.lock);

	return ret ? ret : count;
}

static ssize_t block_lock_store(struct kobject *kobj, struct kobj_attribute *attr,
				const char *buf, size_t count)
{
	return block_range_store(buf, count, true);
}

static ssize_t block_unlock_store(struct kobject *kobj, struct kobj_attribute *attr,
				  const char *buf, size_t count)
{
	return block_range_store(buf, count, false);
}

static ssize_t global_lock_store(struct kobject *kobj, struct kobj_attribute *attr,
				 const char *buf, size_t count)
{
	u8 val;
	int ret;

	ret = kstrtou8(buf, 0, &val);
	if (ret || val != 1)
		return -EINVAL;

	mutex_lock(&wp_ctx.lock);
	ret = flash_global_lock_locked();
	mutex_unlock(&wp_ctx.lock);

	return ret ? ret : count;
}

static struct kobj_attribute wps_attr = __ATTR(wps, 0600, wps_show, wps_store);
static struct kobj_attribute block_locked_attr = __ATTR(block_locked, 0400, block_locked_show, NULL);
static struct kobj_attribute block_lock_attr = __ATTR(block_lock, 0200, NULL, block_lock_store);
static struct kobj_attribute block_unlock_attr = __ATTR(block_unlock, 0200, NULL, block_unlock_store);
static struct kobj_attribute global_lock_attr = __ATTR(global_lock, 0200, NULL, global_lock_store);

static struct attribute *wp_attrs[] = {
	&wps_attr.attr,
	&block_locked_attr.attr,
	&block_lock_attr.attr,
	&block_unlock_attr.attr,
	&global_lock_attr.attr,
	NULL,
};

static const struct attribute_group wp_attr_group = {
	.attrs = wp_attrs,
};

/* ---------- Module lifecycle ---------- */

static int match_ospi0_cs0(struct device *dev, const void *data)
{
	struct spi_device *spi = to_spi_device(dev);
	struct spi_controller *ctlr = spi->controller;

	if (!ctlr || !ctlr->dev.parent)
		return 0;

	return strcmp(dev_name(ctlr->dev.parent), OSPI0_DEV_NAME) == 0 &&
	       spi_get_chipselect(spi, 0) == 0;
}

static int __init iot2050_flash_wp_init(void)
{
	struct device *dev;
	u8 jedec_id[3];
	int ret;

	if (spi_dev && spi_dev[0] != '\0')
		dev = bus_find_device_by_name(&spi_bus_type, NULL, spi_dev);
	else
		dev = bus_find_device(&spi_bus_type, NULL, NULL, match_ospi0_cs0);

	if (!dev) {
		pr_err("OSPI SPI-NOR device not found\n");
		return -ENODEV;
	}

	wp_ctx.spi = to_spi_device(dev);

	wp_ctx.dma_buf = kmalloc(DMA_BUF_SIZE, GFP_KERNEL);
	if (!wp_ctx.dma_buf) {
		ret = -ENOMEM;
		goto err_put_dev;
	}

	mutex_lock(&wp_ctx.lock);
	ret = flash_read_id_locked(jedec_id);
	mutex_unlock(&wp_ctx.lock);
	if (ret) {
		pr_err("failed to read JEDEC ID: %d\n", ret);
		goto err_free_buf;
	}

	if (jedec_id[0] != WINBOND_MFR_ID && !force) {
		pr_err("unsupported flash manufacturer 0x%02x (expected Winbond 0xef; use force=1 to override)\n",
		       jedec_id[0]);
		ret = -ENODEV;
		goto err_free_buf;
	}

	if (jedec_id[2] >= 16 && jedec_id[2] <= 24) {
		wp_ctx.flash_size = 1U << jedec_id[2];
	} else {
		pr_warn("unexpected JEDEC capacity code 0x%02x, clamping to 16 MB\n",
			jedec_id[2]);
		wp_ctx.flash_size = FLASH_MAX_3B_SIZE;
	}

	wp_ctx.kobj = kobject_create_and_add(DRV_NAME, kernel_kobj);
	if (!wp_ctx.kobj) {
		ret = -ENOMEM;
		goto err_free_buf;
	}

	ret = sysfs_create_group(wp_ctx.kobj, &wp_attr_group);
	if (ret) {
		pr_err("failed to create sysfs group: %d\n", ret);
		goto err_put_kobj;
	}

	pr_info("attached to %s (JEDEC ID %02x%02x%02x, size 0x%x)\n",
		dev_name(&wp_ctx.spi->dev),
		jedec_id[0], jedec_id[1], jedec_id[2],
		wp_ctx.flash_size);
	return 0;

err_put_kobj:
	kobject_put(wp_ctx.kobj);
err_free_buf:
	kfree(wp_ctx.dma_buf);
err_put_dev:
	put_device(&wp_ctx.spi->dev);
	return ret;
}

static void __exit iot2050_flash_wp_exit(void)
{
	sysfs_remove_group(wp_ctx.kobj, &wp_attr_group);
	kobject_put(wp_ctx.kobj);
	kfree(wp_ctx.dma_buf);
	put_device(&wp_ctx.spi->dev);
	pr_info("unloaded\n");
}

module_init(iot2050_flash_wp_init);
module_exit(iot2050_flash_wp_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Siemens AG");
MODULE_DESCRIPTION("IOT2050 SPI-NOR Flash WPS Write Protection Control");
