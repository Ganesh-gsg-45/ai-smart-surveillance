# ESP32-CAM Direct Cloud Uploader Firmware

Uploads JPEG frames directly from your ESP32-CAM to the Render Flask backend over verified HTTPS (`GTS Root R4` Root CA) with Bearer-token authentication. No PC gateway or Cloudflare Tunnel is required.

## Flashing Instructions (Arduino IDE)

1. Open `esp32_cam_cloud_uploader.ino` in Arduino IDE (with ESP32 board package installed).
2. Copy `secrets.example.h` to `secrets.h` in the same folder.
3. Open **System Settings** (`/settings`) on your Render dashboard, enter your `SURVEILLANCE_ADMIN_KEY`, and click **Generate Pairing Token**.
4. Paste your Wi-Fi SSID, Wi-Fi password, and the generated `DEVICE_TOKEN` into `secrets.h`.
5. Select **Board: AI Thinker ESP32-CAM**, connect GPIO 0 to GND for flashing, click **Upload**, then remove GPIO 0 from GND and press **RST**.
