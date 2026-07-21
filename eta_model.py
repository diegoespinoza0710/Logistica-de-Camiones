import pickle
import os
import numpy as np
from sklearn.linear_model import SGDRegressor
from sklearn.preprocessing import StandardScaler
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import uvicorn

# ==================== CONFIGURACIÓN ====================
MODEL_FILE = "modelo_eta.pkl"
SCALER_FILE = "scaler_eta.pkl"

# ==================== CLASES PARA LOS ENDPOINTS ====================
class TripPrediction(BaseModel):
    distancia_km: float
    tiempo_base_minutos: float
    peso_carga_toneladas: float
    clima: int  # 1=despejado, 2=lluvia, 3=tormenta
    trafico: int  # 1=bajo, 2=medio, 3=alto

class TripComplete(BaseModel):
    distancia_km: float
    tiempo_base_minutos: float
    peso_carga_toneladas: float
    clima: int
    trafico: int
    tiempo_real_minutos: float

# ==================== INICIALIZAR FASTAPI ====================
app = FastAPI(title="ETA API sin GPS", description="Predicción de tiempo de llegada con aprendizaje secuencial")

# ==================== VARIABLES GLOBALES ====================
model = None
scaler = None
total_trips = 0

# ==================== FUNCIÓN PARA GUARDAR MODELO ====================
def save_model():
    global model, scaler
    if model is not None:
        with open(MODEL_FILE, 'wb') as f:
            pickle.dump(model, f)
        with open(SCALER_FILE, 'wb') as f:
            pickle.dump(scaler, f)
        print(f"✅ Modelo guardado en {MODEL_FILE}")

# ==================== FUNCIÓN PARA CARGAR O CREAR MODELO ====================
def load_or_create_model():
    global model, scaler, total_trips
    
    if os.path.exists(MODEL_FILE) and os.path.exists(SCALER_FILE):
        with open(MODEL_FILE, 'rb') as f:
            model = pickle.load(f)
        with open(SCALER_FILE, 'rb') as f:
            scaler = pickle.load(f)
        print(f"✅ Modelo cargado desde {MODEL_FILE}")
        total_trips = 10
    else:
        print("🆕 Creando modelo nuevo con datos simulados...")
        
        X_init = np.array([
            [100, 120, 5, 1, 1],
            [150, 180, 8, 1, 2],
            [80, 95, 3, 2, 1],
            [200, 240, 10, 1, 3],
            [50, 60, 2, 1, 1],
            [120, 145, 6, 2, 2],
            [180, 215, 9, 3, 2],
            [90, 108, 4, 1, 2],
            [250, 300, 12, 2, 3],
            [70, 84, 3, 1, 1],
        ])
        
        y_init = np.array([130, 195, 100, 260, 65, 155, 235, 118, 325, 90])
        
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X_init)
        
        model = SGDRegressor(
            max_iter=1000,
            tol=1e-3,
            penalty='l2',
            alpha=0.0001,
            learning_rate='adaptive',
            eta0=0.01,
            random_state=42
        )
        
        model.partial_fit(X_scaled, y_init)
        save_model()
        total_trips = len(X_init)
        print(f"✅ Modelo inicial creado con {total_trips} viajes simulados")
    
    return model, scaler

# ==================== ENDPOINT 1: PREDECIR ====================
@app.post("/predict")
async def predict(trip: TripPrediction):
    global model, scaler
    
    if model is None or scaler is None:
        load_or_create_model()
    
    # Si el modelo existe, predecir
    if model is not None:
        try:
            X = np.array([[trip.distancia_km, trip.tiempo_base_minutos, 
                           trip.peso_carga_toneladas, trip.clima, trip.trafico]])
            X_scaled = scaler.transform(X)
            prediccion = model.predict(X_scaled)[0]
            
            horas = int(prediccion // 60)
            minutos = int(prediccion % 60)
            
            return {
                "status": "success",
                "tiempo_estimado_minutos": round(prediccion, 1),
                "tiempo_estimado": f"{horas}h {minutos}min",
                "modelo_entrenado": True,
                "viajes_procesados": total_trips
            }
        except Exception as e:
            return {
                "status": "warning",
                "tiempo_estimado_minutos": trip.tiempo_base_minutos,
                "tiempo_estimado": f"{int(trip.tiempo_base_minutos // 60)}h {int(trip.tiempo_base_minutos % 60)}min",
                "modelo_entrenado": False,
                "error": str(e),
                "mensaje": "Usando tiempo base por error en el modelo"
            }
    else:
        # Fallback: usar tiempo base
        return {
            "status": "fallback",
            "tiempo_estimado_minutos": trip.tiempo_base_minutos,
            "tiempo_estimado": f"{int(trip.tiempo_base_minutos // 60)}h {int(trip.tiempo_base_minutos % 60)}min",
            "modelo_entrenado": False,
            "mensaje": "Modelo no disponible, usando tiempo base"
        }

# ==================== ENDPOINT 2: COMPLETAR VIAJE (REENTRENAR) ====================
@app.post("/complete-trip")
async def complete_trip(trip: TripComplete):
    global model, scaler, total_trips
    
    if model is None or scaler is None:
        load_or_create_model()
    
    if model is not None:
        try:
            X = np.array([[trip.distancia_km, trip.tiempo_base_minutos, 
                           trip.peso_carga_toneladas, trip.clima, trip.trafico]])
            X_scaled = scaler.transform(X)
            y = np.array([trip.tiempo_real_minutos])
            
            # Reentrenar con el nuevo dato (online learning)
            model.partial_fit(X_scaled, y)
            total_trips += 1
            
            # Guardar modelo actualizado
            save_model()
            
            # Calcular diferencia entre predicción anterior y realidad
            prediccion_anterior = model.predict(X_scaled)[0]
            diferencia = abs(prediccion_anterior - trip.tiempo_real_minutos)
            
            return {
                "status": "success",
                "mensaje": "Viaje registrado y modelo actualizado",
                "viajes_totales": total_trips,
                "tiempo_real_minutos": trip.tiempo_real_minutos,
                "error_absoluto_minutos": round(diferencia, 1)
            }
        except Exception as e:
            return {
                "status": "error",
                "mensaje": f"Error al actualizar modelo: {str(e)}"
            }
    else:
        return {
            "status": "error",
            "mensaje": "Modelo no disponible"
        }

# ==================== ENDPOINT 3: ESTADO ====================
@app.get("/status")
async def status():
    global model, total_trips
    
    return {
        "status": "online",
        "modelo_cargado": model is not None,
        "viajes_procesados": total_trips,
        "modelo_archivo": MODEL_FILE if os.path.exists(MODEL_FILE) else None
    }

# ==================== INICIALIZACIÓN ====================
@app.on_event("startup")
async def startup_event():
    load_or_create_model()
    print("=" * 50)
    print("🚚 API de ETA sin GPS iniciada")
    print(f"📊 Viajes iniciales: {total_trips}")
    print("📍 Endpoints disponibles:")
    print("   POST /predict - Predecir tiempo de viaje")
    print("   POST /complete-trip - Registrar viaje real y reentrenar")
    print("   GET /status - Ver estado del modelo")
    print("=" * 50)

@app.post("/retrain")
async def retrain_model(data: dict):
    """Reentrena el modelo con múltiples viajes históricos"""
    global model, scaler, total_trips
    
    trips = data.get("trips", [])
    if len(trips) < 3:
        return {"success": False, "message": "Se necesitan al menos 3 viajes para reentrenar"}
    
    try:
        X_batch = []
        y_batch = []
        
        for trip in trips:
            X_batch.append([
                trip["distancia_km"],
                trip["tiempo_base_minutos"],
                trip["peso_carga_toneladas"],
                trip["clima"],
                trip["trafico"]
            ])
            y_batch.append(trip["tiempo_real_minutos"])
        
        X_scaled = scaler.transform(np.array(X_batch))
        
        # Reentrenar parcialmente con todos los datos
        for i in range(5):  # Múltiples épocas para mejor aprendizaje
            model.partial_fit(X_scaled, np.array(y_batch))
        
        total_trips += len(trips)
        save_model()
        
        return {"success": True, "message": f"Modelo reentrenado con {len(trips)} viajes", "total_trips": total_trips}
    except Exception as e:
        return {"success": False, "message": str(e)}
# ==================== MAIN ====================
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)