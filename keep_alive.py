import os
from flask import Flask
from threading import Thread

app = Flask('')

@app.route('/')
@app.route('/health')
def home():
    return "✅ NEXUS GUARD está vivo!"

def run():
    app.run(host='0.0.0.0', port=int(os.getenv("PORT", "8080")))

def keep_alive():
    t = Thread(target=run)
    t.daemon = True
    t.start()
    print("🌐 Servidor web iniciado en puerto 8080")