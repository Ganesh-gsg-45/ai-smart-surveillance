#ifndef SECRETS_H
#define SECRETS_H

// Wi-Fi Credentials (keep secrets.h out of Git)
#define WIFI_SSID       "YOUR_WIFI_SSID"
#define WIFI_PASSWORD   "YOUR_WIFI_PASSWORD"

// Render Backend Endpoint & Device Identity
#define CAMERA_ID       "ESP32-CAM-01"
#define CLOUD_UPLOAD_URL "https://ai-smart-surveillance.onrender.com/api/esp32/frame"

// Private revocable Bearer token generated in System Settings (/settings)
#define DEVICE_TOKEN    "PASTE_YOUR_BEARER_TOKEN_HERE"

// Frame upload interval in milliseconds (2000 - 3000 ms recommended)
#define UPLOAD_INTERVAL_MS 2500

#endif
