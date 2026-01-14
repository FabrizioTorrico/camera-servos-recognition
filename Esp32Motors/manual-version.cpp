#include <Arduino.h>
#include <ESP32Servo.h>

// Definimos los dos objetos servo
Servo servoVertical;   // El que ya tenías (W/S)
Servo servoHorizontal; // El nuevo (A/D)

// Definición de Pines
int pinVertical = 27;   // Tu primer servo
int pinHorizontal = 26; // Tu segundo servo (Nuevo)

// Variables de posición (arrancan en el centro)
int anguloVert = 90;
int anguloHoriz = 90;

// Paso de movimiento (cuantos grados se mueve por toque)
int paso = 5; 

void setup() {
  Serial.begin(115200);
  Serial.println("\n\n=== SISTEMA PAN & TILT ACTIVO ===");
  Serial.println("Controles:");
  Serial.println("  W / S  -> Mover Vertical (Pin 27)");
  Serial.println("  A / D  -> Mover Horizontal (Pin 26)");
  Serial.println("-------------------------------------");

  // Conectamos los servos
  // Usamos rangos seguros (500-2400) para servos SG90
  servoVertical.attach(pinVertical, 500, 2400);
  servoHorizontal.attach(pinHorizontal, 500, 2400);

  // Ponemos ambos en el centro al iniciar
  servoVertical.write(anguloVert);
  servoHorizontal.write(anguloHoriz);
  
  Serial.print("Posición Inicial -> V: ");
  Serial.print(anguloVert);
  Serial.print(" | H: ");
  Serial.println(anguloHoriz);
}

void loop() {
  if (Serial.available() > 0) {
    char comando = Serial.read();
    
    // Ignoramos saltos de línea
    if (comando == '\n' || comando == '\r') return;

    bool huboMovimiento = false;

    // --- CONTROL VERTICAL (PIN 27) ---
    if (comando == 'w' || comando == 'W') {
      anguloVert += paso; // Suma grados (Arriba)
      huboMovimiento = true;
    } 
    else if (comando == 's' || comando == 'S') {
      anguloVert -= paso; // Resta grados (Abajo)
      huboMovimiento = true;
    }

    // --- CONTROL HORIZONTAL (PIN 26) ---
    if (comando == 'a' || comando == 'A') { // A suele ser izquierda
      anguloHoriz += paso; // Suma grados
      huboMovimiento = true;
    }
    else if (comando == 'd' || comando == 'D') { // D suele ser derecha
      anguloHoriz -= paso; // Resta grados
      huboMovimiento = true;
    }

    // --- ACTUALIZACIÓN ---
    if (huboMovimiento) {
      // 1. Evitamos romper los motores (Limitador 0-180)
      anguloVert = constrain(anguloVert, 0, 180);
      anguloHoriz = constrain(anguloHoriz, 0, 180);

      // 2. Movemos los motores
      servoVertical.write(anguloVert);
      servoHorizontal.write(anguloHoriz);

      // 3. Mostramos info en pantalla
      Serial.print("V: ");
      Serial.print(anguloVert);
      Serial.print("°  |  H: ");
      Serial.print(anguloHoriz);
      Serial.println("°");
    }
  }
}