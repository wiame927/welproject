import os 
import tempfile
import requests

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

import pandas as pd
from ortools.sat.python import cp_model

# -------------------------------
# 0️⃣ Configuration de l'application FastAPI
# -------------------------------
# Récupérer le nom de l'application (utile pour les environnements de déploiement)
APP_NAME = os.getenv("RENDER_EXTERNAL_HOSTNAME", "SaaS Emploi du Temps")
app = FastAPI(title=APP_NAME)

# Permet au frontend d'appeler l'API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Servir les fichiers statiques (CSS, JS) depuis un répertoire 'static'
# **Assurez-vous que vos fichiers CSS/JS sont dans un dossier nommé 'static'**
app.mount("/static", StaticFiles(directory="static"), name="static")

# Endpoint pour la page d'accueil (index.html)
@app.get("/")
async def root():
    return FileResponse("index.html")

# Endpoint pour la page d'inscription (signup.html)
@app.get("/signup.html")
async def signup_page():
    return FileResponse("signup.html")
    
# Endpoint pour le dashboard (Correction du typo)
@app.get("/dashboard.html")
async def dashboard_page():
    # Sert le fichier dashboard.html
    return FileResponse("dashboard.html")

# -------------------------------
# 1️⃣ Config Gemini (Chargement de la Clé depuis l'Environnement)
# -------------------------------
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
# L'API Key DOIT être chargée depuis une variable d'environnement sur Render
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") 

if not GEMINI_API_KEY:
    print("ATTENTION: GEMINI_API_KEY n'est pas définie. Les suggestions Gemini ne fonctionneront pas.")

# -------------------------------
# 2️⃣ Génération planning OR-Tools
# -------------------------------
def generate_schedule(teachers, rooms, subjects, groups, timeslots):
    model = cp_model.CpModel()
    x = {}
    
    # S'assurer que les dataframes ont une colonne 'id' pour la modélisation
    if 'id' not in teachers.columns: teachers['id'] = range(len(teachers))
    if 'id' not in rooms.columns: rooms['id'] = range(len(rooms))
    if 'id' not in subjects.columns: subjects['id'] = range(len(subjects))
    if 'id' not in groups.columns: groups['id'] = range(len(groups))
    if 'id' not in timeslots.columns: timeslots['id'] = range(len(timeslots))

    for subj in subjects.itertuples():
        for grp in groups.itertuples():
            for room in rooms.itertuples():
                for slot in timeslots.itertuples():
                    x[(subj.id, grp.id, room.id, slot.id)] = model.NewBoolVar(
                        f"x_s{subj.id}_g{grp.id}_r{room.id}_t{slot.id}"
                    )

    # Contrainte 1: Chaque sujet pour un groupe planifié une fois
    for subj in subjects.itertuples():
        for grp in groups.itertuples():
            model.Add(
                sum(
                    x[(subj.id, grp.id, room.id, slot.id)]
                    for room in rooms.itertuples()
                    for slot in timeslots.itertuples()
                ) == 1
            )

    # Contrainte 2: Pas de double réservation de salle
    for room in rooms.itertuples():
        for slot in timeslots.itertuples():
            model.Add(
                sum(
                    x[(subj.id, grp.id, room.id, slot.id)]
                    for subj in subjects.itertuples()
                    for grp in groups.itertuples()
                ) <= 1
            )

    # Contrainte 3: Pas de double réservation d’enseignant
    for teacher in teachers.itertuples():
        if 'teacher_id' in subjects.columns:
            teacher_subjects = subjects[subjects.teacher_id == teacher.id]
        else:
            teacher_subjects = subjects 
            
        for slot in timeslots.itertuples():
            model.Add(
                sum(
                    x[(subj.id, grp.id, room.id, slot.id)]
                    for subj in teacher_subjects.itertuples()
                    for grp in groups.itertuples()
                    for room in rooms.itertuples()
                ) <= 1
            )

    solver = cp_model.CpSolver()
    status = solver.Solve(model)
    if status not in [cp_model.FEASIBLE, cp_model.OPTIMAL]:
        return None

    schedule_output = []
    for (subj_id, grp_id, room_id, slot_id), var in x.items():
        if solver.Value(var) == 1:
            schedule_output.append({
                "subject_id": int(subj_id),
                "group_id": int(grp_id),
                "room_id": int(room_id),
                "timeslot_id": int(slot_id)
            })

    return pd.DataFrame(schedule_output)

# -------------------------------
# 3️⃣ Appel Gemini pour suggestions
# -------------------------------
def gemini_suggestions(schedule_df, teachers, rooms, groups):
    prompt_text = (
        "Analyze this scheduling data for potential improvements or conflicts. "
        "Here are the details:\n"
        f"Teachers: {teachers.to_dict(orient='records')}\n"
        f"Rooms: {rooms.to_dict(orient='records')}\n"
        f"Groups: {groups.to_dict(orient='records')}\n"
        f"Generated Schedule (subject_id, group_id, room_id, timeslot_id):\n{schedule_df.to_dict(orient='records')}\n\n"
        "Provide a list of 3 concise suggestions for optimization or review."
    )
    
    payload = {
        "contents": [
            {"parts": [{"text": prompt_text}]}
        ]
    }
    headers = {
        "Content-Type": "application/json",
        "X-goog-api-key": GEMINI_API_KEY
    }
    
    if not GEMINI_API_KEY:
         return ["Erreur: Clé Gemini API non configurée. Impossible d'obtenir des suggestions."]

    try:
        response = requests.post(GEMINI_API_URL, headers=headers, json=payload)
        response.raise_for_status()
        result = response.json()
        
        suggestions_text = result['candidates'][0]['content']['parts'][0]['text']
        return [s.strip() for s in suggestions_text.split('\n') if s.strip()]
        
    except requests.exceptions.HTTPError as e:
         return [f"Erreur HTTP lors de l'appel à Gemini ({response.status_code}): Vérifiez la clé API."]
    except Exception as e:
        return [f"Erreur lors de l'appel à Gemini : {str(e)}"]

# -------------------------------
# 4️⃣ Endpoint FastAPI
# -------------------------------
@app.post("/generate_schedule")
async def generate_schedule_api(
    teachers_file: UploadFile = File(...),
    rooms_file: UploadFile = File(...),
    subjects_file: UploadFile = File(...),
    groups_file: UploadFile = File(...),
    timeslots_file: UploadFile = File(...)
):
    temp_files = []
    try:
        # Écrire les fichiers uploadés temporairement
        for f in [teachers_file, rooms_file, subjects_file, groups_file, timeslots_file]:
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
            content = await f.read()
            tmp.write(content)
            tmp.close()
            temp_files.append(tmp.name)

        # Lire les fichiers
        teachers = pd.read_excel(temp_files[0])
        rooms = pd.read_excel(temp_files[1])
        subjects = pd.read_excel(temp_files[2])
        groups = pd.read_excel(temp_files[3])
        timeslots = pd.read_excel(temp_files[4])
        
        # Générer l'horaire
        schedule_df = generate_schedule(teachers, rooms, subjects, groups, timeslots)
        
        if schedule_df is None or schedule_df.empty:
            return JSONResponse(
                content={"errors": ["Aucune solution trouvée. Vérifiez que la capacité de salles/temps de travail est suffisante."]},
                status_code=400
            )

        # Obtenir les suggestions de Gemini
        suggestions = gemini_suggestions(schedule_df, teachers, rooms, groups)

        return {
            "schedule": schedule_df.to_dict(orient="records"),
            "suggestions": suggestions
        }
    
    except Exception as e:
        return JSONResponse(
            content={"errors": [f"Erreur de traitement : {type(e).__name__}: {str(e)}"]},
            status_code=500
        )
    finally:
        # Nettoyer les fichiers temporaires
        for tmp_file in temp_files:
            if os.path.exists(tmp_file):
                os.unlink(tmp_file)