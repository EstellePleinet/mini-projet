from flask import Flask, request, render_template, send_from_directory, render_template_string
from werkzeug.utils import secure_filename
import psycopg
import hashlib
import requests
import os

app = Flask(__name__)
UPLOAD_FOLDER = "images"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# --- Config ---
DB = {
    "host": os.getenv("DB_HOST", "host.docker.internal"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("DB_NAME", "stories"),
    "user": os.getenv("DB_USER", "user"),
    "password": os.getenv("DB_PASSWORD", "pwd"),
}

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
MODEL = os.getenv("OLLAMA_MODEL", "llama3.2-vision")

# --- Connexion simple ---
def db():
    return psycopg.connect(**DB, autocommit=True)

# --- Création table (toujours avec cursor) ---
with db() as conn, conn.cursor() as cur:
    cur.execute("""
        CREATE TABLE IF NOT EXISTS images_story (
            id SERIAL PRIMARY KEY,
            image_hash TEXT UNIQUE,
            filename TEXT,
            vision TEXT,
            story TEXT
        );
    """)

# --- Appel Ollama ---
def ollama_generate(prompt, images=None):
    payload = {"model": MODEL, "prompt": prompt, "stream": False}
    if images:
        payload["images"] = images
    r = requests.post(f"{OLLAMA_URL}/api/generate", json=payload, timeout=300)
    return r.json().get("response", "").strip()

# --- Analyse image ---
def describe(path):
    return ollama_generate("Décris cette image en français.", images=[path])

# --- Page principale ---
@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        f = request.files["img"]
        name = secure_filename(f.filename)
        path = os.path.join(UPLOAD_FOLDER, name)
        data = f.read()

        img_hash = hashlib.sha256(data).hexdigest()

        # Vérifie si déjà en BD
        with db() as conn, conn.cursor() as cur:
            cur.execute("SELECT story FROM images_story WHERE image_hash=%s", (img_hash,))
            row = cur.fetchone()
            if row:
                return render_template("gallery.html", filename=name, story=row[0])

        # Sauvegarde image
        with open(path, "wb") as out:
            out.write(data)

        # Vision + histoire
        vision = describe(path)
        story = ollama_generate(f"Écris une courte histoire en français basée sur : {vision}")

        # Insert BD
        with db() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO images_story(image_hash, filename, vision, story) VALUES (%s,%s,%s,%s)",
                (img_hash, name, vision, story)
            )

        return render_template("gallery.html", filename=name, story=story)

    return render_template("index.html")

# --- Image brute ---
@app.route("/image/<name>")
def image(name):
    return send_from_directory(UPLOAD_FOLDER, secure_filename(name))

# --- Liste images ---
@app.route("/images")
def images():
    with db() as conn, conn.cursor() as cur:
        cur.execute("SELECT filename, story FROM images_story")
        rows = cur.fetchall()

    html = """
    <h2>Images enregistrées</h2>
    <a href="/">Retour</a>
    <table border=1>
    {% for f,s in rows %}
      <tr>
        <td><img src="/image/{{f}}" width="150"><br>{{f}}</td>
        <td style="max-width:400px;white-space:pre-wrap">{{s}}</td>
      </tr>
    {% endfor %}
    </table>
    """
    return render_template_string(html, rows=rows)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
