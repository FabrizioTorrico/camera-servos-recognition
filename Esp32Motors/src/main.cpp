#include <Arduino.h>
#include <WiFi.h>
#include <ESP32Servo.h>

// --- CONFIGURACIÓN ---
const char* ssid = "Ysabela";
const char* password = "sanclemente21";
const char* serverIP = "192.168.100.8";
const int serverPort = 5555;

// Pines
const int PIN_PAN = 12;
const int PIN_TILT = 13;

WiFiClient client;
Servo servoPan, servoTilt;

// Variables para suavizar movimiento (opcional, pero recomendado)
int currentPan = 90;
int currentTilt = 90;

void setup() {
  Serial.begin(115200); // Start serial communication at 115200 baud
  // Optional: Clear any initial garbage data from bootloader
  Serial.flush(); // Wait for any pending data to be sent
  while (Serial.available()) { // Read and discard any incoming garbage
    Serial.read();
  }
  Serial.println("ESP32 Ready!");  
  
  // Asignar servos
  servoPan.attach(PIN_PAN, 500, 2400);
  servoTilt.attach(PIN_TILT, 500, 2400);
  
  // Posición inicial
  servoPan.write(currentPan);
  servoTilt.write(currentTilt);

  client.setTimeout(50);

  // Conexión WiFi
  Serial.print("Conectando a WiFi");
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500); Serial.print(".");
  }
  Serial.println("\nWiFi Conectado.");
}

void loop() {
  // Re-conexión automática
  if (!client.connected()) {
    Serial.println("Intentando conectar al Servidor Central...");
    if (client.connect(serverIP, serverPort)) {
      Serial.println("✅ Conectado al Cerebro (PC).");
    } else {
      delay(2000); // Esperar antes de reintentar
      return;
    }
  }

  // Lectura de datos
  if (client.available()) {
    // Leemos hasta el salto de linea que envía Python
    String data = client.readStringUntil('\n'); 
    
    // Protocolo esperado: "MOV:90:120"
    data.trim();

    // 2. FILTRO DE SEGURIDAD: ¿Hay datos reales?
    if (data.length() > 0) {

        // 3. LOGICA
        if (data.startsWith("MOV")) {
          int first = data.indexOf(':');
          int second = data.indexOf(':', first + 1);
          
          if (first > 0 && second > 0) {
            // Extraemos los strings numéricos
            String panStr = data.substring(first + 1, second);
            String tiltStr = data.substring(second + 1);

            // Verificamos que sean números válidos (opcional pero seguro)
            if (panStr.length() > 0 && tiltStr.length() > 0) {
                int targetPan = panStr.toInt();
                int targetTilt = tiltStr.toInt();

                // Solo movemos si cambió (Tu optimización)
                if (targetPan != currentPan) {
                    servoPan.write(targetPan);
                    currentPan = targetPan;
                }
                
                if (targetTilt != currentTilt) {
                    servoTilt.write(targetTilt);
                    currentTilt = targetTilt;
                }
            }
          }
        }
    }
  }
}