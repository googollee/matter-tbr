# 参考资料

此目录保存外部参考资料(规格书、原理图等),随仓库提交;体积大的文件(如 STEP 模型)不提交,只记录下载方式。

文件和下载说明:
- `esp-thread-br-schematic-v1.3.pdf`:ESP Thread Border Router v1.3 原理图(Espressif 提供),来源:<https://dl.espressif.com/dl/schematics/esp_thread_br_zigbee_gw_schematics_v1.3.pdf>(官方下载页:<https://docs.espressif.com/projects/esp-thread-br/en/latest/hardware_platforms.html>)。v1.2 已没有公开链接。我们用的开发板是 v1.2,v1.3 与它有改动,J4 排针的信号分配未逐项核对,以板子丝印为准
- 板子 3D 模型(STEP,2024-04 版,32.7 MB,不放进仓库),设计外壳时量尺寸用;外壳里的开发板包络(`enclosure/enclosure.scad` 的 `dev_board`)就是从它量得的。下载:<https://dl.espressif.com/dl/schematics/ESP-Thread%20BR&Zigbee%20GW_V1.zip>(zip 里的 `ESP-Thread BR&Zigbee GW_V1-202404.STEP`)
- `esp-thread-br-board-front.webp`:板子正面实物图,带元件标注。来源:<https://docs.espressif.com/projects/esp-thread-br/en/latest/hardware_platforms.html>
- `waveshare-1.54inch-e-paper-v2-datasheet.pdf`:Waveshare 1.54" 墨水屏 V2 规格书(200×200,24 脚 FPC,机械图、引脚定义,第 1.6 节是参考电路)。来源:<https://files.waveshare.com/wiki/common/1.54inch_e-paper_V2_Datasheet.pdf>。规格书没有写控制器型号;SSD1681 来自 Espressif `esp_lcd_ssd1681` 示例(用的是 Waveshare 1.54" V2)
- `waveshare-1.54inch-e-paper-module-schematic.pdf`:Waveshare 1.54" 墨水屏转接板(Module)原理图,单页。升压电路和 FPC 座的去耦电容可以和规格书第 1.6 节互相对照;转接板上的电平转换、LDO 我们用不上。来源:<https://files.waveshare.com/upload/5/5b/1.54inch_e-Paper_Schematic.pdf>(wiki 页:<https://www.waveshare.com/wiki/1.54inch_e-Paper_Module_Manual>)

量得的关键尺寸:PCB 51 × 51 mm(含天线 51.4 × 62.6);J4 排针 2×13、间距 2.54,列中心 x = 2.77 / 5.31,行中心 y = 2.59 + 2.54k(原点为板子左下角,H2 在上、USB 在右);无安装孔。STEP 里看不出 PCB 厚度,需实测。
