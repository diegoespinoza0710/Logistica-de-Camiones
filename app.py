from flask import Flask, render_template, request, redirect, url_for, flash, send_file
import sqlite3
from datetime import datetime, timedelta
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import os
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
import joblib
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
import openpyxl
import requests
import json

app = Flask(__name__)
app.secret_key = 'tu_clave_secreta_aqui'

# ==================== CONFIGURACIÓN API ETA ====================
ETA_API_URL = "http://localhost:8001"

def predecir_eta(distancia_km, tiempo_base_minutos, peso_carga, clima, trafico):
    """Predice el tiempo de llegada usando el modelo ETA"""
    try:
        response = requests.post(
            f"{ETA_API_URL}/predict",
            json={
                "distancia_km": distancia_km,
                "tiempo_base_minutos": tiempo_base_minutos,
                "peso_carga_toneladas": peso_carga,
                "clima": clima,
                "trafico": trafico
            },
            timeout=5
        )
        if response.status_code == 200:
            data = response.json()
            return {
                "success": True,
                "minutos": data.get("tiempo_estimado_minutos", tiempo_base_minutos),
                "texto": data.get("tiempo_estimado", f"{tiempo_base_minutos} min"),
                "viajes_procesados": data.get("viajes_procesados", 0)
            }
        else:
            return {"success": False, "minutos": tiempo_base_minutos, "texto": f"{tiempo_base_minutos} min (error)"}
    except Exception as e:
        print(f"Error conectando a API ETA: {e}")
        return {"success": False, "minutos": tiempo_base_minutos, "texto": f"{tiempo_base_minutos} min (sin conexión)"}

def registrar_eta_real(distancia_km, tiempo_base_minutos, peso_carga, clima, trafico, tiempo_real_minutos):
    """Registra un viaje real para reentrenar el modelo ETA"""
    try:
        response = requests.post(
            f"{ETA_API_URL}/complete-trip",
            json={
                "distancia_km": distancia_km,
                "tiempo_base_minutos": tiempo_base_minutos,
                "peso_carga_toneladas": peso_carga,
                "clima": clima,
                "trafico": trafico,
                "tiempo_real_minutos": tiempo_real_minutos
            },
            timeout=5
        )
        return response.status_code == 200
    except Exception as e:
        print(f"Error registrando viaje real en ETA: {e}")
        return False

def obtener_estado_eta():
    """Obtiene el estado del modelo ETA"""
    try:
        response = requests.get(f"{ETA_API_URL}/status", timeout=5)
        if response.status_code == 200:
            return response.json()
        return None
    except:
        return None

# ------------------ Configuración de Auth ------------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin):
    def __init__(self, id, username):
        self.id = id
        self.username = username

@login_manager.user_loader
def load_user(user_id):
    conn = conectar_db()
    user = conn.execute("SELECT id, username FROM usuarios WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if user:
        return User(user['id'], user['username'])
    return None

# ------------------ Conexión a la base de datos ------------------
def conectar_db():
    conn = sqlite3.connect("logistica.db")
    conn.row_factory = sqlite3.Row
    return conn

# ------------------ Crear tablas ------------------
def crear_tablas():
    conn = conectar_db()
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    )
    """)
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS camiones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        placa TEXT NOT NULL,
        modelo TEXT,
        conductor TEXT,
        anio INTEGER,
        capacidad REAL,
        fecha_adquisicion DATE,
        soat_vencimiento DATE,
        revision_tecnica_vencimiento DATE,
        tarjeta_propiedad_vencimiento DATE,
        permiso_circulacion_vencimiento DATE,
        habilitacion_vehicular_vencimiento DATE,
        seguro_vehicular_vencimiento DATE,
        certificado_gases_vencimiento DATE,
        permiso_mtc_vencimiento DATE,
        km_ultimo_aceite INTEGER,
        km_proximo_aceite INTEGER,
        km_ultimo_filtros INTEGER,
        km_proximo_filtros INTEGER,
        km_ultimo_llantas INTEGER,
        km_proximo_llantas INTEGER,
        km_ultimo_frenos INTEGER,
        km_proximo_frenos INTEGER,
        km_ultimo_preventivo INTEGER,
        km_proximo_preventivo INTEGER,
        km_ultimo_correctivo INTEGER,
        km_proximo_correctivo INTEGER,
        km_ultimo_alineamiento INTEGER,
        km_proximo_alineamiento INTEGER,
        km_ultimo_bateria INTEGER,
        km_proximo_bateria INTEGER
    )
    """)
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS conductores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        dni TEXT,
        licencia TEXT,
        categoria TEXT,
        telefono TEXT,
        vencimiento DATE,
        direccion TEXT
    )
    """)
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS cambios_aceite (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        camion_id INTEGER NOT NULL,
        fecha DATE NOT NULL,
        kilometraje INTEGER NOT NULL,
        proximo_cambio INTEGER NOT NULL,
        observaciones TEXT,
        FOREIGN KEY (camion_id) REFERENCES camiones(id)
    )
    """)
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS historial_mantenimiento (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        camion_id INTEGER,
        kilometraje REAL,
        combustible REAL,
        averias REAL,
        carga REAL,
        rutas REAL,
        resultado TEXT,
        fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS gastos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        camion_id INTEGER NOT NULL,
        tipo TEXT NOT NULL,
        monto REAL NOT NULL,
        descripcion TEXT,
        fecha DATE DEFAULT CURRENT_DATE,
        FOREIGN KEY (camion_id) REFERENCES camiones(id)
    )
    """)
    
    conn.execute("""
    CREATE TABLE IF NOT EXISTS historial_eta (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        camion_id INTEGER,
        distancia_km REAL,
        tiempo_base REAL,
        peso_carga REAL,
        clima INTEGER,
        trafico INTEGER,
        eta_minutos REAL,
        fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (camion_id) REFERENCES camiones(id)
    )
    """)
    
    try:
        cur = conn.execute("SELECT COUNT(*) FROM usuarios")
        count = cur.fetchone()[0]
        if count == 0:
            admin_user = os.environ.get("ADMIN_USERNAME", "admin")
            admin_pass = os.environ.get("ADMIN_PASSWORD")
            flask_env = os.environ.get("FLASK_ENV", "development")
            if admin_pass:
                hashed_pw = generate_password_hash(admin_pass)
                conn.execute("INSERT INTO usuarios (username, password) VALUES (?, ?)", (admin_user, hashed_pw))
            elif flask_env != "production":
                conn.execute("INSERT INTO usuarios (username, password) VALUES (?, ?)", ("admin", "admin"))
    except Exception as e:
        print(f"⚠️ No se pudo crear usuario inicial: {e}")

    conn.commit()
    conn.close()

# ------------------ Actualizar tabla camiones (agregar columnas nuevas si faltan) ------------------
def actualizar_tabla_camiones():
    try:
        conn = conectar_db()
        cursor = conn.execute("PRAGMA table_info(camiones)")
        columnas_existentes = [col[1] for col in cursor.fetchall()]
        
        # Columnas que ya existían
        if 'conductor' not in columnas_existentes:
            conn.execute("ALTER TABLE camiones ADD COLUMN conductor TEXT")
        if 'fecha_adquisicion' not in columnas_existentes:
            conn.execute("ALTER TABLE camiones ADD COLUMN fecha_adquisicion DATE")
        
        # Documentos legales (fechas)
        docs = [
            'soat_vencimiento', 'revision_tecnica_vencimiento', 'tarjeta_propiedad_vencimiento',
            'permiso_circulacion_vencimiento', 'habilitacion_vehicular_vencimiento',
            'seguro_vehicular_vencimiento', 'certificado_gases_vencimiento', 'permiso_mtc_vencimiento'
        ]
        for doc in docs:
            if doc not in columnas_existentes:
                conn.execute(f"ALTER TABLE camiones ADD COLUMN {doc} DATE")
        
        # Mantenimiento (kilometrajes)
        mantenimientos = [
            'km_ultimo_aceite', 'km_proximo_aceite',
            'km_ultimo_filtros', 'km_proximo_filtros',
            'km_ultimo_llantas', 'km_proximo_llantas',
            'km_ultimo_frenos', 'km_proximo_frenos',
            'km_ultimo_preventivo', 'km_proximo_preventivo',
            'km_ultimo_correctivo', 'km_proximo_correctivo',
            'km_ultimo_alineamiento', 'km_proximo_alineamiento',
            'km_ultimo_bateria', 'km_proximo_bateria'
        ]
        for campo in mantenimientos:
            if campo not in columnas_existentes:
                conn.execute(f"ALTER TABLE camiones ADD COLUMN {campo} INTEGER")
        
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"❌ Error al actualizar tabla camiones: {e}")

# ------------------ Machine Learning Mantenimiento ------------------
def entrenar_modelo():
    conn = conectar_db()
    df = pd.read_sql_query("SELECT kilometraje, combustible, averias, carga, rutas, resultado FROM historial_mantenimiento", conn)
    conn.close()

    if len(df) < 10:
        print("Not enough data to train ML model. Using threshold logic.")
        return None

    X = df[['kilometraje', 'combustible', 'averias', 'carga', 'rutas']]
    y = df['resultado'].apply(lambda x: 1 if x == 'Revisión Recomendada' else 0)

    model = RandomForestClassifier(n_estimators=100, random_state=42)
    model.fit(X, y)
    
    joblib.dump(model, 'modelo_mantenimiento.pkl')
    return model

def predecir_mantenimiento(km, comb, aver, carg, rut):
    try:
        model = joblib.load('modelo_mantenimiento.pkl')
        prediction = model.predict([[km, comb, aver, carg, rut]])
        return "Revisión Recomendada" if prediction[0] == 1 else "Estado Normal"
    except:
        umbral = 80
        if km > umbral or comb > umbral or aver > umbral or carg > umbral or rut > umbral:
            return "Revisión Recomendada"
        return "Estado Normal"

# ------------------ Rutas de Autenticación ------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        env_admin_user = os.environ.get("ADMIN_USERNAME", "admin")
        env_admin_pass = os.environ.get("ADMIN_PASSWORD")
        if env_admin_pass and username == env_admin_user and password == env_admin_pass:
            conn = conectar_db()
            try:
                user_row = conn.execute("SELECT * FROM usuarios WHERE username = ?", (username,)).fetchone()
                hashed_pw = generate_password_hash(env_admin_pass)
                if not user_row:
                    conn.execute("INSERT INTO usuarios (username, password) VALUES (?, ?)", (username, hashed_pw))
                    conn.commit()
                    user_row = conn.execute("SELECT * FROM usuarios WHERE username = ?", (username,)).fetchone()
                else:
                    stored = user_row["password"]
                    matches = stored == env_admin_pass
                    if not matches:
                        try:
                            matches = check_password_hash(stored, env_admin_pass)
                        except Exception:
                            matches = False
                    if not matches:
                        conn.execute("UPDATE usuarios SET password = ? WHERE username = ?", (hashed_pw, username))
                        conn.commit()
                        user_row = conn.execute("SELECT * FROM usuarios WHERE username = ?", (username,)).fetchone()
            finally:
                conn.close()

            if user_row:
                user = User(user_row['id'], user_row['username'])
                login_user(user)
                return redirect(url_for('dashboard'))
        
        conn = conectar_db()
        user_row = conn.execute("SELECT * FROM usuarios WHERE username = ?", (username,)).fetchone()
        conn.close()
        
        if user_row and (user_row['password'] == password or check_password_hash(user_row['password'], password)):
            user = User(user_row['id'], user_row['username'])
            login_user(user)
            return redirect(url_for('dashboard'))
        
        flash('Usuario o contraseña incorrectos', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

# ------------------ Rutas principales ------------------
@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/dashboard', methods=['GET', 'POST'])
@login_required
def dashboard():
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    
    notificaciones = []
    
    conductores_vencen = conn.execute("""
        SELECT nombre, vencimiento FROM conductores 
        WHERE date(vencimiento) <= date('now', '+15 days')
    """).fetchall()
    for c in conductores_vencen:
        notificaciones.append(f"⚠️ Licencia de {c['nombre']} vence el {c['vencimiento']}")

    gastos_totales = conn.execute("""
        SELECT c.placa, SUM(g.monto) as total 
        FROM camiones c 
        LEFT JOIN gastos g ON c.id = g.camion_id 
        GROUP BY c.id
    """).fetchall()

    conn.close()
    
    alertas_detalle = obtener_alertas_camiones()
    resultado = None
    datos_prediccion = None
    
    if request.method == 'POST':
        try:
            km = float(request.form['kilometraje'])
            comb = float(request.form['combustible'])
            aver = float(request.form['averias'])
            carg = float(request.form['carga'])
            rut = float(request.form['rutas'])
            camion_id = int(request.form['camion_id'])
            
            resultado = predecir_mantenimiento(km, comb, aver, carg, rut)
            datos_prediccion = {
                'km': km, 'comb': comb, 'aver': aver, 'carg': carg, 'rut': rut
            }
            
            conn = conectar_db()
            conn.execute("""
                INSERT INTO historial_mantenimiento 
                (camion_id, kilometraje, combustible, averias, carga, rutas, resultado)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (camion_id, km, comb, aver, carg, rut, resultado))
            conn.commit()
            conn.close()
            flash('✅ Análisis de mantenimiento guardado', 'success')
            
        except Exception as e:
            flash(f'❌ Error en el análisis: {str(e)}', 'danger')
            resultado = "Error en los datos"
            datos_prediccion = None
    
    return render_template("dashboard.html", 
                           camiones=camiones, 
                           alertas_detalle=alertas_detalle,
                           resultado=resultado, 
                           datos_prediccion=datos_prediccion,
                           notificaciones=notificaciones,
                           gastos_totales=gastos_totales,
                           show_banner=True)

# ------------------ Rutas ETA ------------------
@app.route('/eta')
@login_required
def eta():
    conn = conectar_db()
    camiones = conn.execute("SELECT id, placa, modelo FROM camiones").fetchall()
    conn.close()
    
    estado_eta = obtener_estado_eta()
    
    return render_template("eta.html", 
                         camiones=camiones,
                         estado_eta=estado_eta,
                         show_banner=False)

@app.route('/estimar_eta', methods=['POST'])
@login_required
def estimar_eta():
    try:
        camion_id = request.form.get('camion_id')
        distancia_km = float(request.form.get('distancia_km', 0))
        tiempo_base_minutos = float(request.form.get('tiempo_base_minutos', 0))
        peso_carga = float(request.form.get('peso_carga', 0))
        clima = int(request.form.get('clima', 1))
        trafico = int(request.form.get('trafico', 1))
        
        resultado = predecir_eta(distancia_km, tiempo_base_minutos, peso_carga, clima, trafico)
        
        flash(f"🚚 ETA estimado: {resultado['texto']}", "info")
        
        conn = conectar_db()
        conn.execute("""
            INSERT INTO historial_eta (camion_id, distancia_km, tiempo_base, peso_carga, clima, trafico, eta_minutos, fecha)
            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (camion_id, distancia_km, tiempo_base_minutos, peso_carga, clima, trafico, resultado['minutos']))
        conn.commit()
        conn.close()
        
    except Exception as e:
        flash(f"❌ Error al estimar ETA: {str(e)}", "danger")
    
    return redirect(url_for('eta'))

@app.route('/registrar_viaje_real', methods=['POST'])
@login_required
def registrar_viaje_real():
    try:
        distancia_km = float(request.form.get('distancia_km', 0))
        tiempo_base_minutos = float(request.form.get('tiempo_base_minutos', 0))
        peso_carga = float(request.form.get('peso_carga', 0))
        clima = int(request.form.get('clima', 1))
        trafico = int(request.form.get('trafico', 1))
        tiempo_real_minutos = float(request.form.get('tiempo_real_minutos', 0))
        
        if registrar_eta_real(distancia_km, tiempo_base_minutos, peso_carga, clima, trafico, tiempo_real_minutos):
            flash(f"✅ Viaje real registrado. El modelo ETA ha sido actualizado.", "success")
        else:
            flash(f"⚠️ No se pudo conectar con el servidor ETA.", "warning")
            
    except Exception as e:
        flash(f"❌ Error al registrar viaje: {str(e)}", "danger")
    
    return redirect(url_for('eta'))

# ==================== API ENDPOINTS PARA ETA (MAPA) ====================
@app.route('/estimar_eta_api', methods=['POST'])
@login_required
def estimar_eta_api():
    try:
        data = request.get_json()
        resultado = predecir_eta(
            data['distancia_km'],
            data['tiempo_base_minutos'],
            data['peso_carga_toneladas'],
            data['clima'],
            data['trafico']
        )
        return {
            "texto": resultado['texto'],
            "minutos": resultado['minutos'],
            "viajes_procesados": resultado['viajes_procesados']
        }
    except Exception as e:
        return {"error": str(e), "texto": "Error", "minutos": 0}, 500

@app.route('/registrar_viaje_real_api', methods=['POST'])
@login_required
def registrar_viaje_real_api():
    try:
        data = request.get_json()
        success = registrar_eta_real(
            data['distancia_km'],
            data['tiempo_base_minutos'],
            data['peso_carga_toneladas'],
            data['clima'],
            data['trafico'],
            data['tiempo_real_minutos']
        )
        if success:
            return {"mensaje": "✅ Viaje registrado. El modelo ha aprendido."}
        else:
            return {"mensaje": "⚠️ Error al conectar con el servidor ETA"}, 500
    except Exception as e:
        return {"mensaje": f"Error: {str(e)}"}, 500

@app.route('/retrain_eta_model', methods=['POST'])
@login_required
def retrain_eta_model():
    """Reentrena el modelo ETA con todos los datos históricos de la tabla historial_eta"""
    try:
        conn = conectar_db()
        historial = conn.execute("""
            SELECT distancia_km, tiempo_base, peso_carga, clima, trafico, eta_minutos 
            FROM historial_eta 
            WHERE eta_minutos > 0 AND distancia_km > 0
            ORDER BY fecha DESC
        """).fetchall()
        conn.close()
        
        if len(historial) < 3:
            return {"success": False, "error": "Se necesitan al menos 3 registros para reentrenar el modelo"}
        
        # Preparar datos para la API ETA
        trips = []
        for row in historial:
            trips.append({
                "distancia_km": row["distancia_km"],
                "tiempo_base_minutos": row["tiempo_base"],
                "peso_carga_toneladas": row["peso_carga"],
                "clima": row["clima"],
                "trafico": row["trafico"],
                "tiempo_real_minutos": row["eta_minutos"]
            })
        
        # Enviar a la API ETA para reentrenamiento completo
        response = requests.post(
            "http://localhost:8001/retrain",
            json={"trips": trips},
            timeout=30
        )
        
        if response.status_code == 200:
            data = response.json()
            return {"success": True, "trips": len(historial), "message": data.get("message", "Modelo reentrenado")}
        else:
            return {"success": False, "error": f"Error en servidor ETA: {response.status_code}"}
            
    except Exception as e:
        print(f"Error en retrain_eta_model: {e}")
        return {"success": False, "error": str(e)}

# ================== CALENDARIO DE DESCANSOS ==================

@app.route('/calendario_descansos')
@login_required
def calendario_descansos():
    """Página principal del calendario de descansos"""
    conn = conectar_db()
    
    # Obtener todos los conductores para el selector
    conductores = conn.execute("SELECT id, nombre FROM conductores ORDER BY nombre").fetchall()
    
    # Obtener todos los descansos para el calendario
    descansos = conn.execute("""
        SELECT d.*, c.nombre as conductor_nombre 
        FROM descansos_conductores d
        JOIN conductores c ON d.conductor_id = c.id
        ORDER BY d.fecha_inicio DESC
    """).fetchall()
    
    conn.close()
    
    return render_template("calendario_descansos.html", 
                         conductores=conductores,
                         descansos=descansos,
                         show_banner=False)


@app.route('/agregar_descanso', methods=['GET', 'POST'])
@login_required
def agregar_descanso():
    if request.method == 'POST':
        try:
            conductor_id = request.form['conductor_id']
            fecha_inicio = request.form['fecha_inicio']
            fecha_fin = request.form['fecha_fin']
            motivo = request.form['motivo']
            observaciones = request.form.get('observaciones', '')
            estado = request.form.get('estado', 'Pendiente')
            
            conn = conectar_db()
            conn.execute("""
                INSERT INTO descansos_conductores (conductor_id, fecha_inicio, fecha_fin, motivo, observaciones, estado)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (conductor_id, fecha_inicio, fecha_fin, motivo, observaciones, estado))
            conn.commit()
            conn.close()
            
            flash('✅ Descanso registrado correctamente', 'success')
            return redirect(url_for('calendario_descansos'))
        except Exception as e:
            flash(f'❌ Error al registrar descanso: {str(e)}', 'danger')
            return redirect(url_for('agregar_descanso'))
    
    # GET: mostrar formulario
    conn = conectar_db()
    conductores = conn.execute("SELECT id, nombre FROM conductores ORDER BY nombre").fetchall()
    conn.close()
    return render_template("agregar_descanso.html", conductores=conductores)


@app.route('/eliminar_descanso/<int:id>')
@login_required
def eliminar_descanso(id):
    """Elimina un descanso del calendario"""
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM descansos_conductores WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Descanso eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar descanso: {str(e)}', 'danger')
    
    return redirect(url_for('calendario_descansos'))


@app.route('/editar_descanso/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_descanso(id):
    """Edita un descanso existente"""
    conn = conectar_db()
    
    if request.method == 'POST':
        try:
            conductor_id = request.form['conductor_id']
            fecha_inicio = request.form['fecha_inicio']
            fecha_fin = request.form['fecha_fin']
            motivo = request.form['motivo']
            observaciones = request.form.get('observaciones', '')
            estado = request.form.get('estado', 'Pendiente')
            
            conn.execute("""
                UPDATE descansos_conductores 
                SET conductor_id=?, fecha_inicio=?, fecha_fin=?, motivo=?, observaciones=?, estado=?
                WHERE id=?
            """, (conductor_id, fecha_inicio, fecha_fin, motivo, observaciones, estado, id))
            conn.commit()
            conn.close()
            flash('✅ Descanso actualizado', 'success')
            return redirect(url_for('calendario_descansos'))
        except Exception as e:
            flash(f'❌ Error al actualizar: {str(e)}', 'danger')
            return redirect(url_for('editar_descanso', id=id))
    
    # GET: mostrar formulario con datos
    descanso = conn.execute("SELECT * FROM descansos_conductores WHERE id = ?", (id,)).fetchone()
    conductores = conn.execute("SELECT id, nombre FROM conductores ORDER BY nombre").fetchall()
    conn.close()
    
    if not descanso:
        flash('❌ Descanso no encontrado', 'danger')
        return redirect(url_for('calendario_descansos'))
    
    return render_template("editar_descanso.html", descanso=descanso, conductores=conductores)


@app.route('/api/descansos')
@login_required
def api_descansos():
    """API para obtener descansos en formato JSON (para el calendario)"""
    conn = conectar_db()
    descansos = conn.execute("""
        SELECT d.id, d.conductor_id, c.nombre as conductor, d.fecha_inicio, d.fecha_fin, d.motivo, d.estado
        FROM descansos_conductores d
        JOIN conductores c ON d.conductor_id = c.id
        ORDER BY d.fecha_inicio
    """).fetchall()
    conn.close()
    
    return {"descansos": [dict(row) for row in descansos]}

# ------------------ Gestión de Gastos ------------------
@app.route('/gastos', methods=['GET', 'POST'])
@login_required
def gastos():
    if request.method == 'POST':
        try:
            camion_id = request.form['camion_id']
            tipo = request.form['tipo']
            monto = request.form['monto']
            desc = request.form['descripcion']
            conn = conectar_db()
            conn.execute("INSERT INTO gastos (camion_id, tipo, monto, descripcion) VALUES (?, ?, ?, ?)",
                        (camion_id, tipo, monto, desc))
            conn.commit()
            conn.close()
            flash('✅ Gasto registrado', 'success')
            return redirect(url_for('gastos'))
        except Exception as e:
            flash(f'❌ Error al registrar gasto: {str(e)}', 'danger')
            return redirect(url_for('gastos'))
    
    conn = conectar_db()
    lista_gastos = conn.execute("""
        SELECT g.*, c.placa FROM gastos g 
        JOIN camiones c ON g.camion_id = c.id 
        ORDER BY g.fecha DESC
    """).fetchall()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    return render_template("gastos.html", 
                         gastos=lista_gastos, 
                         camiones=camiones,
                         show_banner=False)

@app.route('/eliminar_gasto/<int:id>')
@login_required
def eliminar_gasto(id):
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM gastos WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Gasto eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar gasto: {str(e)}', 'danger')
    return redirect(url_for('gastos'))

@app.route('/editar_gasto/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_gasto(id):
    conn = conectar_db()
    if request.method == 'POST':
        try:
            camion_id = request.form['camion_id']
            tipo = request.form['tipo']
            monto = request.form['monto']
            descripcion = request.form['descripcion']
            fecha = request.form['fecha']
            
            conn.execute("""
                UPDATE gastos 
                SET camion_id = ?, tipo = ?, monto = ?, descripcion = ?, fecha = ?
                WHERE id = ?
            """, (camion_id, tipo, monto, descripcion, fecha, id))
            conn.commit()
            conn.close()
            flash('✅ Gasto actualizado', 'success')
            return redirect(url_for('gastos'))
        except Exception as e:
            flash(f'❌ Error al actualizar gasto: {str(e)}', 'danger')
    
    gasto = conn.execute("SELECT * FROM gastos WHERE id = ?", (id,)).fetchone()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    
    if not gasto:
        flash('❌ Gasto no encontrado', 'danger')
        return redirect(url_for('gastos'))
        
    return render_template("editar_gasto.html", gasto=gasto, camiones=camiones)

@app.route('/agregar_gasto', methods=['GET', 'POST'])
@login_required
def agregar_gasto():
    if request.method == 'POST':
        try:
            camion_id = request.form['camion_id']
            tipo = request.form['tipo']
            monto = request.form['monto']
            descripcion = request.form.get('descripcion', '')
            fecha = request.form.get('fecha', datetime.now().strftime('%Y-%m-%d'))
            
            conn = conectar_db()
            conn.execute("""
                INSERT INTO gastos (camion_id, tipo, monto, descripcion, fecha)
                VALUES (?, ?, ?, ?, ?)
            """, (camion_id, tipo, monto, descripcion, fecha))
            conn.commit()
            conn.close()
            flash('✅ Gasto registrado correctamente', 'success')
            return redirect(url_for('gastos'))
        except Exception as e:
            flash(f'❌ Error al registrar gasto: {str(e)}', 'danger')
            return redirect(url_for('agregar_gasto'))
    
    # GET: mostrar formulario
    conn = conectar_db()
    camiones = conn.execute("SELECT id, placa, modelo FROM camiones").fetchall()
    conn.close()
    return render_template("agregar_gasto.html", camiones=camiones, now=datetime.now().strftime('%Y-%m-%d'))

# ------------------ Funciones auxiliares ------------------
def obtener_alertas_camiones():
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    alertas_detalle = []
    
    for camion in camiones:
        cambio = conn.execute("""
            SELECT kilometraje, proximo_cambio 
            FROM cambios_aceite 
            WHERE camion_id = ? 
            ORDER BY id DESC LIMIT 1
        """, (camion["id"],)).fetchone()
        
        if cambio:
            km_actual = cambio["kilometraje"]
            km_proximo = cambio["proximo_cambio"]
            if km_proximo > 0:
                porcentaje = min(int((km_actual / km_proximo) * 100), 100)
                alertas_detalle.append({
                    "placa": camion["placa"],
                    "kilometraje": km_actual,
                    "porcentaje": porcentaje
                })
    
    conn.close()
    return alertas_detalle

# ------------------ Rutas Camiones ------------------
@app.route('/camiones')
@login_required
def index_camiones():
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    return render_template("index_logistica.html", 
                         camiones=camiones,
                         show_banner=False)

@app.route('/agregar_camion', methods=['GET', 'POST'])
@login_required
def agregar_camion():
    if request.method == 'POST':
        try:
            # Datos básicos
            placa = request.form['placa']
            modelo = request.form['modelo']
            conductor = request.form.get('conductor', '')
            fecha_adquisicion = request.form.get('fecha_adquisicion', None)
            
            # Documentos legales
            soat = request.form.get('soat_vencimiento', None)
            revision = request.form.get('revision_tecnica_vencimiento', None)
            tarjeta = request.form.get('tarjeta_propiedad_vencimiento', None)
            permiso_circ = request.form.get('permiso_circulacion_vencimiento', None)
            habilitacion = request.form.get('habilitacion_vehicular_vencimiento', None)
            seguro = request.form.get('seguro_vehicular_vencimiento', None)
            gases = request.form.get('certificado_gases_vencimiento', None)
            permiso_mtc = request.form.get('permiso_mtc_vencimiento', None)
            
            # Mantenimiento
            def int_or_none(val):
                return int(val) if val and val.strip() else None
            
            km_aceite = int_or_none(request.form.get('km_ultimo_aceite'))
            km_prox_aceite = int_or_none(request.form.get('km_proximo_aceite'))
            km_filtros = int_or_none(request.form.get('km_ultimo_filtros'))
            km_prox_filtros = int_or_none(request.form.get('km_proximo_filtros'))
            km_llantas = int_or_none(request.form.get('km_ultimo_llantas'))
            km_prox_llantas = int_or_none(request.form.get('km_proximo_llantas'))
            km_frenos = int_or_none(request.form.get('km_ultimo_frenos'))
            km_prox_frenos = int_or_none(request.form.get('km_proximo_frenos'))
            km_preventivo = int_or_none(request.form.get('km_ultimo_preventivo'))
            km_prox_preventivo = int_or_none(request.form.get('km_proximo_preventivo'))
            km_correctivo = int_or_none(request.form.get('km_ultimo_correctivo'))
            km_prox_correctivo = int_or_none(request.form.get('km_proximo_correctivo'))
            km_alineamiento = int_or_none(request.form.get('km_ultimo_alineamiento'))
            km_prox_alineamiento = int_or_none(request.form.get('km_proximo_alineamiento'))
            km_bateria = int_or_none(request.form.get('km_ultimo_bateria'))
            km_prox_bateria = int_or_none(request.form.get('km_proximo_bateria'))
            
            conn = conectar_db()
            conn.execute("""
                INSERT INTO camiones (
                    placa, modelo, conductor, fecha_adquisicion,
                    soat_vencimiento, revision_tecnica_vencimiento, tarjeta_propiedad_vencimiento,
                    permiso_circulacion_vencimiento, habilitacion_vehicular_vencimiento,
                    seguro_vehicular_vencimiento, certificado_gases_vencimiento, permiso_mtc_vencimiento,
                    km_ultimo_aceite, km_proximo_aceite,
                    km_ultimo_filtros, km_proximo_filtros,
                    km_ultimo_llantas, km_proximo_llantas,
                    km_ultimo_frenos, km_proximo_frenos,
                    km_ultimo_preventivo, km_proximo_preventivo,
                    km_ultimo_correctivo, km_proximo_correctivo,
                    km_ultimo_alineamiento, km_proximo_alineamiento,
                    km_ultimo_bateria, km_proximo_bateria
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                placa, modelo, conductor, fecha_adquisicion,
                soat, revision, tarjeta, permiso_circ, habilitacion, seguro, gases, permiso_mtc,
                km_aceite, km_prox_aceite,
                km_filtros, km_prox_filtros,
                km_llantas, km_prox_llantas,
                km_frenos, km_prox_frenos,
                km_preventivo, km_prox_preventivo,
                km_correctivo, km_prox_correctivo,
                km_alineamiento, km_prox_alineamiento,
                km_bateria, km_prox_bateria
            ))
            conn.commit()
            conn.close()
            flash('✅ Camión agregado correctamente', 'success')
            return redirect(url_for('index_camiones'))
        except Exception as e:
            flash(f'❌ Error al agregar: {str(e)}', 'danger')
            return redirect(url_for('agregar_camion'))
    
    # GET: mostrar formulario
    return render_template("agregar_camion.html")

@app.route('/eliminar_camion/<int:id>')
@login_required
def eliminar_camion(id):
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM camiones WHERE id=?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Camión eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar camión: {str(e)}', 'danger')
    return redirect(url_for('index_camiones'))

@app.route('/editar_camion/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_camion(id):
    conn = conectar_db()
    camion = conn.execute("SELECT * FROM camiones WHERE id = ?", (id,)).fetchone()
    if not camion:
        flash('❌ Camión no encontrado', 'danger')
        return redirect(url_for('index_camiones'))
    
    if request.method == 'POST':
        try:
            # Datos básicos
            placa = request.form['placa']
            modelo = request.form['modelo']
            conductor = request.form.get('conductor', '')
            fecha_adquisicion = request.form.get('fecha_adquisicion', None)
            
            # Documentos legales
            soat = request.form.get('soat_vencimiento', None)
            revision = request.form.get('revision_tecnica_vencimiento', None)
            tarjeta = request.form.get('tarjeta_propiedad_vencimiento', None)
            permiso_circ = request.form.get('permiso_circulacion_vencimiento', None)
            habilitacion = request.form.get('habilitacion_vehicular_vencimiento', None)
            seguro = request.form.get('seguro_vehicular_vencimiento', None)
            gases = request.form.get('certificado_gases_vencimiento', None)
            permiso_mtc = request.form.get('permiso_mtc_vencimiento', None)
            
            # Mantenimiento
            def int_or_none(val):
                return int(val) if val and val.strip() else None
            
            km_aceite = int_or_none(request.form.get('km_ultimo_aceite'))
            km_prox_aceite = int_or_none(request.form.get('km_proximo_aceite'))
            km_filtros = int_or_none(request.form.get('km_ultimo_filtros'))
            km_prox_filtros = int_or_none(request.form.get('km_proximo_filtros'))
            km_llantas = int_or_none(request.form.get('km_ultimo_llantas'))
            km_prox_llantas = int_or_none(request.form.get('km_proximo_llantas'))
            km_frenos = int_or_none(request.form.get('km_ultimo_frenos'))
            km_prox_frenos = int_or_none(request.form.get('km_proximo_frenos'))
            km_preventivo = int_or_none(request.form.get('km_ultimo_preventivo'))
            km_prox_preventivo = int_or_none(request.form.get('km_proximo_preventivo'))
            km_correctivo = int_or_none(request.form.get('km_ultimo_correctivo'))
            km_prox_correctivo = int_or_none(request.form.get('km_proximo_correctivo'))
            km_alineamiento = int_or_none(request.form.get('km_ultimo_alineamiento'))
            km_prox_alineamiento = int_or_none(request.form.get('km_proximo_alineamiento'))
            km_bateria = int_or_none(request.form.get('km_ultimo_bateria'))
            km_prox_bateria = int_or_none(request.form.get('km_proximo_bateria'))
            
            conn.execute("""
                UPDATE camiones SET
                    placa=?, modelo=?, conductor=?, fecha_adquisicion=?,
                    soat_vencimiento=?, revision_tecnica_vencimiento=?, tarjeta_propiedad_vencimiento=?,
                    permiso_circulacion_vencimiento=?, habilitacion_vehicular_vencimiento=?,
                    seguro_vehicular_vencimiento=?, certificado_gases_vencimiento=?, permiso_mtc_vencimiento=?,
                    km_ultimo_aceite=?, km_proximo_aceite=?,
                    km_ultimo_filtros=?, km_proximo_filtros=?,
                    km_ultimo_llantas=?, km_proximo_llantas=?,
                    km_ultimo_frenos=?, km_proximo_frenos=?,
                    km_ultimo_preventivo=?, km_proximo_preventivo=?,
                    km_ultimo_correctivo=?, km_proximo_correctivo=?,
                    km_ultimo_alineamiento=?, km_proximo_alineamiento=?,
                    km_ultimo_bateria=?, km_proximo_bateria=?
                WHERE id=?
            """, (
                placa, modelo, conductor, fecha_adquisicion,
                soat, revision, tarjeta, permiso_circ, habilitacion, seguro, gases, permiso_mtc,
                km_aceite, km_prox_aceite,
                km_filtros, km_prox_filtros,
                km_llantas, km_prox_llantas,
                km_frenos, km_prox_frenos,
                km_preventivo, km_prox_preventivo,
                km_correctivo, km_prox_correctivo,
                km_alineamiento, km_prox_alineamiento,
                km_bateria, km_prox_bateria,
                id
            ))
            conn.commit()
            conn.close()
            flash('✅ Camión actualizado correctamente', 'success')
            return redirect(url_for('index_camiones'))
        except Exception as e:
            flash(f'❌ Error al actualizar: {str(e)}', 'danger')
            return redirect(url_for('editar_camion', id=id))
    
    # GET: mostrar formulario con datos
    conn.close()
    return render_template("editar_camion.html", camion=camion)

# ------------------ Rutas Conductores ------------------
@app.route('/conductores')
@login_required
def conductores():
    conn = conectar_db()
    lista = conn.execute("SELECT * FROM conductores").fetchall()
    conn.close()
    
    today_date = datetime.now().date()
    conductores_list = []
    for row in lista:
        conductor = dict(row)
        vencimiento_str = conductor['vencimiento']
        if vencimiento_str:
            try:
                vencimiento_date = datetime.strptime(vencimiento_str, '%Y-%m-%d').date()
                conductor['vencimiento_date'] = vencimiento_date
                days_remaining = (vencimiento_date - today_date).days
                conductor['dias_restantes'] = days_remaining
                if days_remaining < 0: conductor['estado'] = 'expired'
                elif days_remaining <= 30: conductor['estado'] = 'warning'
                else: conductor['estado'] = 'active'
            except:
                conductor['estado'] = 'unknown'
        else:
            conductor['estado'] = 'unknown'
        conductores_list.append(conductor)
    
    return render_template("conductores.html", 
                         conductores=conductores_list,
                         total_drivers=len(conductores_list),
                         active_drivers=len([c for c in conductores_list if c.get('estado') == 'active']),
                         warning_drivers=len([c for c in conductores_list if c.get('estado') == 'warning']),
                         expired_drivers=len([c for c in conductores_list if c.get('estado') == 'expired']),
                         show_banner=False)

@app.route('/agregar_conductor', methods=['GET', 'POST'])
@login_required
def agregar_conductor():
    if request.method == 'POST':
        try:
            conn = conectar_db()
            conn.execute("""
                INSERT INTO conductores (
                    nombre, dni, licencia, categoria, telefono, vencimiento, direccion,
                    examen_medico, examen_psicologico, manejo_defensivo, curso_matpel,
                    primeros_auxilios, manejo_extintores, induccion_seguridad, capacitacion_anual
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                request.form['nombre'],
                request.form['dni'],
                request.form['licencia'],
                request.form['categoria'],
                request.form['telefono'],
                request.form['vencimiento'],
                request.form.get('direccion', ''),
                request.form.get('examen_medico', None),
                request.form.get('examen_psicologico', None),
                request.form.get('manejo_defensivo', None),
                request.form.get('curso_matpel', None),
                request.form.get('primeros_auxilios', None),
                request.form.get('manejo_extintores', None),
                request.form.get('induccion_seguridad', None),
                request.form.get('capacitacion_anual', None)
            ))
            conn.commit()
            conn.close()
            flash('✅ Conductor agregado correctamente', 'success')
            return redirect(url_for('conductores'))
        except Exception as e:
            flash(f'❌ Error al agregar conductor: {str(e)}', 'danger')
            return redirect(url_for('agregar_conductor'))
    
    return render_template("agregar_conductor.html")

@app.route('/editar_conductor/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_conductor(id):
    conn = conectar_db()
    
    if request.method == 'POST':
        try:
            conn.execute("""
                UPDATE conductores SET
                    nombre=?, dni=?, licencia=?, categoria=?, telefono=?, vencimiento=?, direccion=?,
                    examen_medico=?, examen_psicologico=?, manejo_defensivo=?, curso_matpel=?,
                    primeros_auxilios=?, manejo_extintores=?, induccion_seguridad=?, capacitacion_anual=?
                WHERE id=?
            """, (
                request.form['nombre'],
                request.form['dni'],
                request.form['licencia'],
                request.form['categoria'],
                request.form['telefono'],
                request.form['vencimiento'],
                request.form.get('direccion', ''),
                request.form.get('examen_medico', None),
                request.form.get('examen_psicologico', None),
                request.form.get('manejo_defensivo', None),
                request.form.get('curso_matpel', None),
                request.form.get('primeros_auxilios', None),
                request.form.get('manejo_extintores', None),
                request.form.get('induccion_seguridad', None),
                request.form.get('capacitacion_anual', None),
                id
            ))
            conn.commit()
            conn.close()
            flash('✅ Conductor actualizado correctamente', 'success')
            return redirect(url_for('conductores'))
        except Exception as e:
            flash(f'❌ Error al actualizar conductor: {str(e)}', 'danger')
            return redirect(url_for('editar_conductor', id=id))
    
    # GET: mostrar formulario con datos
    conductor = conn.execute("SELECT * FROM conductores WHERE id=?", (id,)).fetchone()
    conn.close()
    
    if not conductor:
        flash('❌ Conductor no encontrado', 'danger')
        return redirect(url_for('conductores'))
    
    return render_template("editar_conductor.html", conductor=conductor)

@app.route('/eliminar_conductor/<int:id>')
@login_required
def eliminar_conductor(id):
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM conductores WHERE id=?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Conductor eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar conductor: {str(e)}', 'danger')
    return redirect(url_for('conductores'))

# ------------------ Rutas Cambios de Aceite ------------------
@app.route('/cambios_aceite')
@login_required
def cambios_aceite():
    conn = conectar_db()
    registros = conn.execute("""
        SELECT ca.*, c.placa FROM cambios_aceite ca 
        JOIN camiones c ON ca.camion_id = c.id ORDER BY ca.id DESC
    """).fetchall()
    conn.close()
    return render_template("cambios_aceite.html", 
                         registros=registros,
                         show_banner=False)

@app.route('/agregar_cambio', methods=['GET', 'POST'])
@login_required
def agregar_cambio():
    if request.method == 'POST':
        try:
            conn = conectar_db()
            conn.execute("""
                INSERT INTO cambios_aceite (camion_id, fecha, kilometraje, proximo_cambio, observaciones)
                VALUES (?, ?, ?, ?, ?)
            """, (request.form['camion_id'], request.form['fecha'], request.form['kilometraje'], 
                  request.form['proximo_cambio'], request.form['observaciones']))
            conn.commit()
            conn.close()
            flash('✅ Registro guardado', 'success')
            return redirect(url_for('cambios_aceite'))
        except Exception as e:
            flash(f'❌ Error al guardar: {str(e)}', 'danger')
    
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    return render_template("agregar_cambio.html", camiones=camiones)

@app.route('/eliminar_cambio/<int:id>')
@login_required
def eliminar_cambio(id):
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM cambios_aceite WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        flash('🗑️ Registro eliminado', 'info')
    except Exception as e:
        flash(f'❌ Error al eliminar registro: {str(e)}', 'danger')
    return redirect(url_for('cambios_aceite'))

@app.route('/editar_cambio_aceite/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_cambio_aceite(id):
    conn = conectar_db()
    if request.method == 'POST':
        try:
            camion_id = request.form['camion_id']
            fecha = request.form['fecha']
            kilometraje = request.form['kilometraje']
            proximo_cambio = request.form['proximo_cambio']
            observaciones = request.form['observaciones']
            
            conn.execute("""
                UPDATE cambios_aceite 
                SET camion_id = ?, fecha = ?, kilometraje = ?, proximo_cambio = ?, observaciones = ?
                WHERE id = ?
            """, (camion_id, fecha, kilometraje, proximo_cambio, observaciones, id))
            conn.commit()
            conn.close()
            flash('✅ Registro actualizado', 'success')
            return redirect(url_for('cambios_aceite'))
        except Exception as e:
            flash(f'❌ Error al actualizar registro: {str(e)}', 'danger')
            return redirect(url_for('cambios_aceite'))
    
    cambio = conn.execute("SELECT * FROM cambios_aceite WHERE id = ?", (id,)).fetchone()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    if not cambio:
        flash('❌ Registro no encontrado', 'danger')
        return redirect(url_for('cambios_aceite'))
    return render_template("editar_cambio_aceite.html", cambio=cambio, camiones=camiones)

@app.route('/historial_mantenimiento')
@login_required
def historial_mantenimiento():
    conn = conectar_db()
    registros = conn.execute("""
        SELECT hm.*, c.placa FROM historial_mantenimiento hm 
        JOIN camiones c ON hm.camion_id = c.id ORDER BY hm.id DESC
    """).fetchall()
    conn.close()
    return render_template("historial_mantenimiento.html", 
                         registros=registros,
                         show_banner=False)

@app.route('/eliminar_analisis/<int:id>')
@login_required
def eliminar_analisis(id):
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM historial_mantenimiento WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Análisis eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar análisis: {str(e)}', 'danger')
    return redirect(url_for('historial_mantenimiento'))

# ================== RUTAS MANTENIMIENTO PREVENTIVO ==================

@app.route('/mantenimiento')
@login_required
def mantenimiento():
    """Página principal de mantenimiento preventivo"""
    conn = conectar_db()
    registros = conn.execute("""
        SELECT m.*, c.placa 
        FROM mantenimiento_preventivo m
        JOIN camiones c ON m.camion_id = c.id 
        ORDER BY m.fecha DESC
    """).fetchall()
    conn.close()
    return render_template("mantenimiento.html", 
                         registros=registros,
                         show_banner=False)

@app.route('/agregar_mantenimiento', methods=['GET', 'POST'])
@login_required
def agregar_mantenimiento():
    """Agregar nuevo registro de mantenimiento"""
    if request.method == 'POST':
        try:
            conn = conectar_db()
            conn.execute("""
                INSERT INTO mantenimiento_preventivo 
                (camion_id, fecha, kilometraje, tipo, km_proximo, observaciones)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                request.form['camion_id'],
                request.form['fecha'],
                request.form['kilometraje'],
                request.form['tipo'],
                request.form.get('km_proximo', None) or None,
                request.form.get('observaciones', '')
            ))
            conn.commit()
            conn.close()
            flash('✅ Registro de mantenimiento guardado', 'success')
            return redirect(url_for('mantenimiento'))
        except Exception as e:
            flash(f'❌ Error al guardar: {str(e)}', 'danger')
            return redirect(url_for('agregar_mantenimiento'))
    
    # GET: mostrar formulario
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    return render_template("agregar_mantenimiento.html", camiones=camiones)

@app.route('/eliminar_mantenimiento/<int:id>')
@login_required
def eliminar_mantenimiento(id):
    """Eliminar registro de mantenimiento"""
    try:
        conn = conectar_db()
        conn.execute("DELETE FROM mantenimiento_preventivo WHERE id = ?", (id,))
        conn.commit()
        conn.close()
        flash('✅ Registro eliminado', 'success')
    except Exception as e:
        flash(f'❌ Error al eliminar: {str(e)}', 'danger')
    return redirect(url_for('mantenimiento'))

@app.route('/editar_mantenimiento/<int:id>', methods=['GET', 'POST'])
@login_required
def editar_mantenimiento(id):
    """Editar registro de mantenimiento"""
    conn = conectar_db()
    
    if request.method == 'POST':
        try:
            conn.execute("""
                UPDATE mantenimiento_preventivo 
                SET camion_id=?, fecha=?, kilometraje=?, tipo=?, km_proximo=?, observaciones=?
                WHERE id=?
            """, (
                request.form['camion_id'],
                request.form['fecha'],
                request.form['kilometraje'],
                request.form['tipo'],
                request.form.get('km_proximo', None) or None,
                request.form.get('observaciones', ''),
                id
            ))
            conn.commit()
            conn.close()
            flash('✅ Registro actualizado', 'success')
            return redirect(url_for('mantenimiento'))
        except Exception as e:
            flash(f'❌ Error al actualizar: {str(e)}', 'danger')
            return redirect(url_for('editar_mantenimiento', id=id))
    
    # GET: mostrar formulario con datos
    registro = conn.execute("SELECT * FROM mantenimiento_preventivo WHERE id = ?", (id,)).fetchone()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()
    
    if not registro:
        flash('❌ Registro no encontrado', 'danger')
        return redirect(url_for('mantenimiento'))
    
    return render_template("editar_mantenimiento.html", registro=registro, camiones=camiones)

# ================== API PARA DASHBOARD ==================

@app.route('/api/alertas')
@login_required
def api_alertas():
    """Retorna alertas de vencimiento para el dashboard"""
    conn = conectar_db()
    
    # Alertas de conductores (licencias próximas a vencer o vencidas)
    conductores = conn.execute("""
        SELECT nombre, licencia, vencimiento,
               CASE 
                   WHEN date(vencimiento) < date('now') THEN 'vencido'
                   WHEN date(vencimiento) <= date('now', '+30 days') THEN 'proximo'
                   ELSE 'vigente'
               END as estado
        FROM conductores 
        WHERE vencimiento IS NOT NULL
    """).fetchall()
    
    # Alertas de camiones (documentos)
    camiones = conn.execute("""
        SELECT placa, 
               'SOAT' as documento, soat_vencimiento as vencimiento,
               CASE 
                   WHEN date(soat_vencimiento) < date('now') THEN 'vencido'
                   WHEN date(soat_vencimiento) <= date('now', '+30 days') THEN 'proximo'
                   ELSE 'vigente'
               END as estado
        FROM camiones 
        WHERE soat_vencimiento IS NOT NULL
        UNION
        SELECT placa, 
               'Revisión Técnica', revision_tecnica_vencimiento,
               CASE 
                   WHEN date(revision_tecnica_vencimiento) < date('now') THEN 'vencido'
                   WHEN date(revision_tecnica_vencimiento) <= date('now', '+30 days') THEN 'proximo'
                   ELSE 'vigente'
               END
        FROM camiones 
        WHERE revision_tecnica_vencimiento IS NOT NULL
        UNION
        SELECT placa, 
               'Seguro Vehicular', seguro_vehicular_vencimiento,
               CASE 
                   WHEN date(seguro_vehicular_vencimiento) < date('now') THEN 'vencido'
                   WHEN date(seguro_vehicular_vencimiento) <= date('now', '+30 days') THEN 'proximo'
                   ELSE 'vigente'
               END
        FROM camiones 
        WHERE seguro_vehicular_vencimiento IS NOT NULL
    """).fetchall()
    
    conn.close()
    
    alertas = []
    for c in conductores:
        alertas.append({
            'placa': c['nombre'],
            'documento': f"Licencia {c['licencia']}",
            'vencimiento': c['vencimiento'],
            'estado': c['estado']
        })
    
    for cam in camiones:
        alertas.append({
            'placa': cam['placa'],
            'documento': cam['documento'],
            'vencimiento': cam['vencimiento'],
            'estado': cam['estado']
        })
    
    return {'alertas': alertas}

@app.route('/api/gastos_totales')
@login_required
def api_gastos_totales():
    """Retorna gastos totales por unidad para el dashboard"""
    conn = conectar_db()
    gastos = conn.execute("""
        SELECT c.placa, COALESCE(SUM(g.monto), 0) as total
        FROM camiones c
        LEFT JOIN gastos g ON c.id = g.camion_id
        GROUP BY c.id
    """).fetchall()
    conn.close()
    
    return {'gastos': [dict(row) for row in gastos]}

# ------------------ Reportes ------------------
@app.route('/reporte/pdf')
@login_required
def reporte_pdf():
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph("REPORTE DE FLOTA - APARCO CARGO EXPRESS E.I.R.L", styles['Title']))
    elements.append(Paragraph(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles['Normal']))
    elements.append(Paragraph("<br/><br/>", styles['Normal']))

    data = [['PLACA', 'MODELO', 'CONDUCTOR', 'ADQUISICIÓN']]
    for c in camiones:
        data.append([c['placa'], c['modelo'], c['conductor'], c['fecha_adquisicion'] or 'N/A'])

    table = Table(data)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#00f2ff")),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.whitesmoke),
        ('GRID', (0, 0), (-1, -1), 1, colors.grey)
    ]))
    elements.append(table)
    
    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name='reporte_flota.pdf', mimetype='application/pdf')

@app.route('/reporte/excel')
@login_required
def reporte_excel():
    conn = conectar_db()
    camiones = conn.execute("SELECT * FROM camiones").fetchall()
    conn.close()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Flota"

    headers = ['PLACA', 'MODELO', 'CONDUCTOR', 'FECHA ADQUISICIÓN']
    ws.append(headers)

    for c in camiones:
        ws.append([c['placa'], c['modelo'], c['conductor'], c['fecha_adquisicion'] or 'N/A'])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name='reporte_flota.xlsx', mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

# ------------------ API Historial ETA ------------------
@app.route('/get_eta_historial')
@login_required
def get_eta_historial():
    conn = conectar_db()
    historial = conn.execute("""
        SELECT h.*, c.placa 
        FROM historial_eta h
        JOIN camiones c ON h.camion_id = c.id
        ORDER BY h.fecha DESC
        LIMIT 50
    """).fetchall()
    conn.close()
    
    return {
        "historial": [dict(row) for row in historial]
    }

# ------------------ Inicialización ------------------
with app.app_context():
    crear_tablas()
    actualizar_tabla_camiones()
    try:
        entrenar_modelo()
    except Exception as e:
        print(f"Aviso: No se pudo entrenar el modelo inicial: {e}")

# ------------------ Main ------------------
if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5001))
    app.run(host='0.0.0.0', port=port, debug=False)