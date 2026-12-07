/*
 * ESP32-CAM Direct-to-Render HTTPS Cloud Uploader
 *
 * - Connects to Wi-Fi with automatic reconnection
 * - Captures JPEG frames via esp_camera_fb_get()
 * - Uploads frames directly to Render over verified HTTPS (WiFiClientSecure + Root CA)
 * - Authenticates with a private revocable Bearer token
 * - Configurable upload interval (default: 2500 ms = 1 frame every 2.5 seconds)
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "secrets.h"

// AI-Thinker ESP32-CAM Pinout
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// GTS Root R4 (Google Trust Services Root CA for *.onrender.com)
static const char* RENDER_ROOT_CA =
"-----BEGIN CERTIFICATE-----\n"
"MIICCTCCAY6gAwIBAgINAgPlwGjvYxqccpBQUjAKBggqhkjOPQQDAzBHMQswCQYD\n"
"VQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEUMBIG\n"
"A1UEAxMLR1RTIFJvb3QgUjQwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAwMDAw\n"
"WjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2Vz\n"
"IExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjQwdjAQBgcqhkjOPQIBBgUrgQQAIgNi\n"
"AATzdHOnaItgrkO4NcWBMHtLSZ37wWHO5t5GvWvVYRg1rkDdc/eJkTBa6zzuhXyi\n"
"QHY7qca4R9gq55KRanPpsXI5nymfopjTX15YhmUPoYRlBtHci8nHc8iMai/lxKvR\n"
"HYqjQjBAMA4GA1UdDwEB/wQEAwIBhjAPBgNVHRMBAf8EBTADAQH/MB0GA1UdDgQW\n"
"BBSATNbrdP9JNqPV2Py1PsVq8JQdjDAKBggqhkjOPQQDAwNpADBmAjEA6ED/g94D\n"
"9J+uHXqnLrmvT/aDHQ4thQEd0dlq7A/Cr8deVl5c1RxYIigL9zC2L7F8AjEA8GE8\n"
"p/SgguMh1YQdc4acLa/KNJvxn7kjNuK8YAOdgLOaVsjh4rsUecrNIdSUtUlD\n"
"-----END CERTIFICATE-----\n";

static const unsigned long HTTP_TIMEOUT_MS = 10000;
static const int MAX_UPLOAD_RETRIES = 2;

unsigned long lastUploadMs = 0;

bool initCamera() {
    camera_config_t config;
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer = LEDC_TIMER_0;
    config.pin_d0 = Y2_GPIO_NUM;
    config.pin_d1 = Y3_GPIO_NUM;
    config.pin_d2 = Y4_GPIO_NUM;
    config.pin_d3 = Y5_GPIO_NUM;
    config.pin_d4 = Y6_GPIO_NUM;
    config.pin_d5 = Y7_GPIO_NUM;
    config.pin_d6 = Y8_GPIO_NUM;
    config.pin_d7 = Y9_GPIO_NUM;
    config.pin_xclk = XCLK_GPIO_NUM;
    config.pin_pclk = PCLK_GPIO_NUM;
    config.pin_vsync = VSYNC_GPIO_NUM;
    config.pin_href = HREF_GPIO_NUM;
    config.pin_sccb_sda = SIOD_GPIO_NUM;
    config.pin_sccb_scl = SIOC_GPIO_NUM;
    config.pin_pwdn = PWDN_GPIO_NUM;
    config.pin_reset = RESET_GPIO_NUM;
    config.xclk_freq_hz = 20000000;
    config.pixel_format = PIXFORMAT_JPEG;

    if (psramFound()) {
        config.frame_size = FRAMESIZE_VGA;  // 640x480
        config.jpeg_quality = 14;
        config.fb_count = 2;
    } else {
        config.frame_size = FRAMESIZE_QVGA; // 320x240
        config.jpeg_quality = 16;
        config.fb_count = 1;
    }

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("[CAM] Init failed: 0x%x\n", err);
        return false;
    }
    Serial.println("[CAM] Initialized successfully.");
    return true;
}

void ensureWifiConnected() {
    if (WiFi.status() == WL_CONNECTED) {
        return;
    }
    Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - start) < 15000) {
        delay(500);
        Serial.print(".");
    }
    Serial.println();

    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("[WIFI] Connected. IP: %s\n", WiFi.localIP().toString().c_str());
    } else {
        Serial.println("[WIFI] Connection failed. Will retry...");
    }
}

bool uploadFrameWithRetry(const uint8_t* buf, size_t len) {
    for (int attempt = 1; attempt <= MAX_UPLOAD_RETRIES; attempt++) {
        WiFiClientSecure client;
        client.setCACert(RENDER_ROOT_CA);

        HTTPClient http;
        http.setTimeout(HTTP_TIMEOUT_MS);
        http.setReuse(false);

        if (!http.begin(client, CLOUD_UPLOAD_URL)) {
            Serial.println("[HTTP] Unable to begin HTTPS connection.");
            delay(500);
            continue;
        }

        http.addHeader("Content-Type", "image/jpeg");
        http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);
        http.addHeader("X-Camera-Id", CAMERA_ID);

        int code = http.POST((uint8_t*)buf, len);
        if (code > 0) {
            Serial.printf("[HTTP] Attempt %d -> %d (%u bytes)\n", attempt, code, (unsigned)len);
            http.end();
            if (code >= 200 && code < 300) {
                return true;
            }
            if (code == 401 || code == 403 || code == 413) {
                // Do not retry auth or payload-size rejections
                return false;
            }
        } else {
            Serial.printf("[HTTP] Attempt %d failed: %s\n", attempt, http.errorToString(code).c_str());
            http.end();
        }
        delay(400 * attempt);
    }
    return false;
}

void setup() {
    Serial.begin(115200);
    Serial.println("\n[BOOT] ESP32-CAM Direct Cloud Uploader");

    if (!initCamera()) {
        Serial.println("[FATAL] Camera init failed. Rebooting in 5s...");
        delay(5000);
        ESP.restart();
    }
    ensureWifiConnected();
}

void loop() {
    ensureWifiConnected();
    if (WiFi.status() != WL_CONNECTED) {
        delay(2000);
        return;
    }

    unsigned long now = millis();
    if (now - lastUploadMs < UPLOAD_INTERVAL_MS) {
        delay(50);
        return;
    }
    lastUploadMs = now;

    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) {
        Serial.println("[CAM] Frame capture failed.");
        return;
    }

    uploadFrameWithRetry(fb->buf, fb->len);
    esp_camera_fb_return(fb);
}
