# Cambiamos a 3.11 para que soporte las versiones de scipy y scikit-learn que tienes
FROM python:3.11-slim

# Instalamos dependencias del sistema necesarias
RUN apt-get update && apt-get install -y \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copiamos el archivo de requisitos
COPY requirements.txt .

# Instalamos las librerías (con un comando para actualizar pip primero)
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Copiamos todo el proyecto
COPY . .

# Exponemos el puerto
EXPOSE 5000

# Ejecutamos la app
CMD ["python", "app.py"]