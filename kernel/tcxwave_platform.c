// SPDX-License-Identifier: GPL-2.0-only
/*
 * Toshiba TCxWave 6140-E45 platform driver
 *
 * Exposes standard Linux backlight_device interfaces for the two Nuvoton
 * NCT6793D PWM channels controlled by the TCxWave 6140-E45 firmware:
 *   - tcxwave_lcd_backlight  : NCT6793D HWM Bank 3, Reg 0x09 (Main LCD PWM3)
 *   - tcxwave_2x20_backlight : NCT6793D HWM Bank 8, Reg 0x09 (2x20 LCD PWM4)
 *
 * Also exposes read-only sysfs attributes for NCT6793D Chip ID (0xD121) and
 * the platform Standard/Upper CMOS state registers (0x66, 0x6E, 0x6F, 0xB0).
 *
 * All HWM I/O accesses (0x0A25/0x0A26) use request_muxed_region() with a
 * driver mutex and restore the original HWM bank register (0x4E) so the
 * driver coexists cleanly with nct6775.
 */

#include <linux/backlight.h>
#include <linux/dmi.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/sysfs.h>
#include <linux/version.h>

#define DRV_NAME "tcxwave_platform"

#define SIO_INDEX_PORT          0x2E
#define SIO_DATA_PORT           0x2F
#define NCT6793D_CHIP_ID        0xD121

#define NCT6793D_HWM_INDEX      0x0A25
#define NCT6793D_HWM_DATA       0x0A26
#define NCT6793D_BANK_REG       0x4E

#define NCT6793D_MAIN_LCD_BANK  3
#define NCT6793D_LCD2X20_BANK   8
#define NCT6793D_PWM_REG        0x09

#define STD_CMOS_INDEX          0x70
#define STD_CMOS_DATA           0x71
#define UPPER_CMOS_INDEX        0x72
#define UPPER_CMOS_DATA         0x73

#define CMOS_BEEPER_REG         0x66
#define CMOS_2X20_LEVEL_REG     0x6E
#define CMOS_ACTIVITY_SRC_REG   0x6F
#define CMOS_MAIN_LEVEL_REG     0xB0

static bool force;
module_param(force, bool, 0444);
MODULE_PARM_DESC(force, "Load driver even if DMI strings do not match TCxWave 6140");

struct tcxwave_data {
	struct mutex lock;
	u16 chip_id;
	struct backlight_device *main_bl;
	struct backlight_device *cust_bl;
};

static struct platform_device *tcxwave_pdev;

static int tcxwave_hwm_read(struct tcxwave_data *data, u8 bank, u8 reg, u8 *val)
{
	u8 orig_bank;

	mutex_lock(&data->lock);
	if (!request_muxed_region(NCT6793D_HWM_INDEX, 2, DRV_NAME)) {
		mutex_unlock(&data->lock);
		return -EBUSY;
	}

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	orig_bank = inb(NCT6793D_HWM_DATA);

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	outb(bank, NCT6793D_HWM_DATA);
	outb(reg, NCT6793D_HWM_INDEX);
	*val = inb(NCT6793D_HWM_DATA);

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	outb(orig_bank, NCT6793D_HWM_DATA);

	release_region(NCT6793D_HWM_INDEX, 2);
	mutex_unlock(&data->lock);
	return 0;
}

static int tcxwave_hwm_write(struct tcxwave_data *data, u8 bank, u8 reg, u8 val)
{
	u8 orig_bank;

	mutex_lock(&data->lock);
	if (!request_muxed_region(NCT6793D_HWM_INDEX, 2, DRV_NAME)) {
		mutex_unlock(&data->lock);
		return -EBUSY;
	}

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	orig_bank = inb(NCT6793D_HWM_DATA);

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	outb(bank, NCT6793D_HWM_DATA);
	outb(reg, NCT6793D_HWM_INDEX);
	outb(val, NCT6793D_HWM_DATA);

	outb(NCT6793D_BANK_REG, NCT6793D_HWM_INDEX);
	outb(orig_bank, NCT6793D_HWM_DATA);

	release_region(NCT6793D_HWM_INDEX, 2);
	mutex_unlock(&data->lock);
	return 0;
}

static int tcxwave_probe_sio_chip_id(u16 *chip_id)
{
	u8 hi, lo;

	if (!request_muxed_region(SIO_INDEX_PORT, 2, DRV_NAME))
		return -EBUSY;

	outb(0x87, SIO_INDEX_PORT);
	outb(0x87, SIO_INDEX_PORT);
	outb(0x20, SIO_INDEX_PORT);
	hi = inb(SIO_DATA_PORT);
	outb(0x21, SIO_INDEX_PORT);
	lo = inb(SIO_DATA_PORT);
	outb(0xAA, SIO_INDEX_PORT);

	release_region(SIO_INDEX_PORT, 2);
	*chip_id = ((u16)hi << 8) | lo;
	return 0;
}

static u8 tcxwave_read_cmos(u16 idx_port, u16 data_port, u8 reg)
{
	outb(reg, idx_port);
	return inb(data_port);
}

static int tcxwave_main_bl_get(struct backlight_device *bd)
{
	struct tcxwave_data *data = bl_get_data(bd);
	u8 val = 0;
	int ret;

	ret = tcxwave_hwm_read(data, NCT6793D_MAIN_LCD_BANK, NCT6793D_PWM_REG, &val);
	return ret ? ret : (int)val;
}

static int tcxwave_main_bl_update(struct backlight_device *bd)
{
	struct tcxwave_data *data = bl_get_data(bd);
	int level = backlight_get_brightness(bd);

	return tcxwave_hwm_write(data, NCT6793D_MAIN_LCD_BANK, NCT6793D_PWM_REG,
				 (u8)clamp_t(int, level, 0, 255));
}

static const struct backlight_ops tcxwave_main_bl_ops = {
	.get_brightness = tcxwave_main_bl_get,
	.update_status  = tcxwave_main_bl_update,
};

static int tcxwave_2x20_bl_get(struct backlight_device *bd)
{
	struct tcxwave_data *data = bl_get_data(bd);
	u8 val = 0;
	int ret;

	ret = tcxwave_hwm_read(data, NCT6793D_LCD2X20_BANK, NCT6793D_PWM_REG, &val);
	return ret ? ret : (int)val;
}

static int tcxwave_2x20_bl_update(struct backlight_device *bd)
{
	struct tcxwave_data *data = bl_get_data(bd);
	int level = backlight_get_brightness(bd);

	return tcxwave_hwm_write(data, NCT6793D_LCD2X20_BANK, NCT6793D_PWM_REG,
				 (u8)clamp_t(int, level, 0, 255));
}

static const struct backlight_ops tcxwave_2x20_bl_ops = {
	.get_brightness = tcxwave_2x20_bl_get,
	.update_status  = tcxwave_2x20_bl_update,
};

static ssize_t chip_id_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct tcxwave_data *data = dev_get_drvdata(dev);

	return sysfs_emit(buf, "0x%04X\n", data->chip_id);
}
static DEVICE_ATTR_RO(chip_id);

static ssize_t cmos_brightness_level_show(struct device *dev,
					  struct device_attribute *attr, char *buf)
{
	u8 val = tcxwave_read_cmos(UPPER_CMOS_INDEX, UPPER_CMOS_DATA, CMOS_MAIN_LEVEL_REG);

	return sysfs_emit(buf, "%u\n", val);
}
static DEVICE_ATTR_RO(cmos_brightness_level);

static ssize_t cmos_2x20_level_show(struct device *dev,
				    struct device_attribute *attr, char *buf)
{
	u8 val = tcxwave_read_cmos(STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_2X20_LEVEL_REG);

	return sysfs_emit(buf, "%u\n", val);
}
static DEVICE_ATTR_RO(cmos_2x20_level);

static ssize_t cmos_beeper_show(struct device *dev,
				struct device_attribute *attr, char *buf)
{
	u8 raw = tcxwave_read_cmos(STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_BEEPER_REG);
	u8 mode = (raw >> 1) & 0x03;

	return sysfs_emit(buf, "%u\n", mode);
}
static DEVICE_ATTR_RO(cmos_beeper);

static ssize_t cmos_activity_source_show(struct device *dev,
					 struct device_attribute *attr, char *buf)
{
	u8 val = tcxwave_read_cmos(STD_CMOS_INDEX, STD_CMOS_DATA, CMOS_ACTIVITY_SRC_REG);

	return sysfs_emit(buf, "%u\n", val);
}
static DEVICE_ATTR_RO(cmos_activity_source);

static struct attribute *tcxwave_attrs[] = {
	&dev_attr_chip_id.attr,
	&dev_attr_cmos_brightness_level.attr,
	&dev_attr_cmos_2x20_level.attr,
	&dev_attr_cmos_beeper.attr,
	&dev_attr_cmos_activity_source.attr,
	NULL,
};
ATTRIBUTE_GROUPS(tcxwave);

static int tcxwave_probe(struct platform_device *pdev)
{
	struct tcxwave_data *data;
	struct backlight_properties props;
	u8 cur_pwm = 0;
	int ret;

	data = devm_kzalloc(&pdev->dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;

	mutex_init(&data->lock);
	platform_set_drvdata(pdev, data);

	ret = tcxwave_probe_sio_chip_id(&data->chip_id);
	if (ret)
		return ret;

	if (data->chip_id != NCT6793D_CHIP_ID && !force) {
		dev_err(&pdev->dev, "Expected NCT6793D chip ID 0x%04X, found 0x%04X\n",
			NCT6793D_CHIP_ID, data->chip_id);
		return -ENODEV;
	}

	memset(&props, 0, sizeof(props));
	props.type = BACKLIGHT_PLATFORM;
	props.max_brightness = 255;

	if (!tcxwave_hwm_read(data, NCT6793D_MAIN_LCD_BANK, NCT6793D_PWM_REG, &cur_pwm))
		props.brightness = cur_pwm;
	data->main_bl = devm_backlight_device_register(&pdev->dev,
						       "tcxwave_lcd_backlight",
						       &pdev->dev, data,
						       &tcxwave_main_bl_ops, &props);
	if (IS_ERR(data->main_bl))
		return PTR_ERR(data->main_bl);

	cur_pwm = 0;
	if (!tcxwave_hwm_read(data, NCT6793D_LCD2X20_BANK, NCT6793D_PWM_REG, &cur_pwm))
		props.brightness = cur_pwm;
	data->cust_bl = devm_backlight_device_register(&pdev->dev,
						       "tcxwave_2x20_backlight",
						       &pdev->dev, data,
						       &tcxwave_2x20_bl_ops, &props);
	if (IS_ERR(data->cust_bl))
		return PTR_ERR(data->cust_bl);

	dev_info(&pdev->dev, "Initialised TCxWave NCT6793D (0x%04X) dual backlight driver\n",
		 data->chip_id);
	return 0;
}

static void tcxwave_remove_common(struct platform_device *pdev)
{
	dev_info(&pdev->dev, "Removed TCxWave platform driver\n");
}

#if LINUX_VERSION_CODE < KERNEL_VERSION(6, 11, 0)
static int tcxwave_remove(struct platform_device *pdev)
{
	tcxwave_remove_common(pdev);
	return 0;
}
#else
static void tcxwave_remove(struct platform_device *pdev)
{
	tcxwave_remove_common(pdev);
}
#endif

static struct platform_driver tcxwave_driver = {
	.driver = {
		.name       = DRV_NAME,
		.dev_groups = tcxwave_groups,
	},
	.probe  = tcxwave_probe,
	.remove = tcxwave_remove,
};

static const struct dmi_system_id tcxwave_dmi_table[] __initconst = {
	{
		.ident = "Toshiba TCxWave 6140",
		.matches = {
			DMI_MATCH(DMI_PRODUCT_NAME, "6140"),
		},
	},
	{
		.ident = "Toshiba TCxWave",
		.matches = {
			DMI_MATCH(DMI_PRODUCT_NAME, "TCxWave"),
		},
	},
	{ }
};
MODULE_DEVICE_TABLE(dmi, tcxwave_dmi_table);

static int __init tcxwave_init(void)
{
	int ret;

	if (!force && !dmi_check_system(tcxwave_dmi_table))
		return -ENODEV;

	ret = platform_driver_register(&tcxwave_driver);
	if (ret)
		return ret;

	tcxwave_pdev = platform_device_register_simple(DRV_NAME, -1, NULL, 0);
	if (IS_ERR(tcxwave_pdev)) {
		ret = PTR_ERR(tcxwave_pdev);
		platform_driver_unregister(&tcxwave_driver);
		return ret;
	}
	return 0;
}

static void __exit tcxwave_exit(void)
{
	platform_device_unregister(tcxwave_pdev);
	platform_driver_unregister(&tcxwave_driver);
}

module_init(tcxwave_init);
module_exit(tcxwave_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Jupiter Belic <io@belic.net>");
MODULE_DESCRIPTION("Toshiba TCxWave 6140-E45 NCT6793D dual backlight and CMOS platform driver");
MODULE_VERSION("0.1.0");
