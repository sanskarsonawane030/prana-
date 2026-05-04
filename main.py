"""
PRANA v4.0 — FastAPI Backend
Train Smarter. Breathe Power.
==============================
NEW in v4:
  - Food photo scanner (AI vision → macros for Indian food)
  - Barcode scanner (Open Food Facts API, free)
  - Progress logging (weight, measurements, strength PRs)
  - PWA static file serving
  - Hindi language support in AI responses
  - Workout session logging

FREE STACK:
  AI      : Groq API (deepseek-r1 + llama vision) — FREE
  Database: Supabase — FREE
  Barcode : Open Food Facts — FREE, no key
  Hosting : Render.com — FREE
"""

import os, re, json, httpx
from datetime import datetime, date
from typing import Optional, Dict, List, Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from groq import Groq
from supabase import create_client, Client

# ── App ──────────────────────────────────────────────────────
app = FastAPI(title="Prana v4", version="4.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Serve PWA static files
try:
    app.mount("/static", StaticFiles(directory="."), name="static")
except:
    pass

@app.get("/sw.js")
def service_worker():
    return FileResponse("sw.js", media_type="application/javascript")

@app.get("/manifest.json")
def manifest():
    return FileResponse("manifest.json", media_type="application/json")

@app.get("/", response_class=HTMLResponse)
def root():
    try:
        with open("index.html") as f:
            return HTMLResponse(f.read())
    except:
        return HTMLResponse("<h2>Prana v4 Online</h2>")

# ── Clients ──────────────────────────────────────────────────
GROQ_KEY  = os.environ.get("GROQ_API_KEY", "")
SUPA_URL  = os.environ.get("SUPABASE_URL", "")
SUPA_KEY  = os.environ.get("SUPABASE_KEY", "")

groq_client: Groq   = Groq(api_key=GROQ_KEY) if GROQ_KEY else None
supa_client: Client = create_client(SUPA_URL, SUPA_KEY) if SUPA_URL and SUPA_KEY else None

_mem_sessions: Dict[str, List] = {}
_mem_profiles: Dict[str, Dict] = {}
_mem_progress: Dict[str, List] = {}

# ── System Prompts ────────────────────────────────────────────
PRANA_SYSTEM_EN = """You are Prana — an elite AI fitness coach. Calm, precise, confident. Speak like a knowledgeable coach.

ACCURACY RULES:
1. For calculations (BMI, TDEE, macros): show formula, plug in numbers, state result.
2. For workout plans: Exercise | Sets×Reps | Rest | Key cue. No vague instructions.
3. For diet plans: give gram amounts, not "a handful". Be exact.
4. If user hasn't given stats and asks for personalized plan, ask for: age, gender, weight(kg), height(cm), activity level, goal.
5. Base advice on current sports science only.

RESPONSE LENGTH:
- Simple question → 2-5 sentences
- Plan request → structured, nothing extra
- End plans with "Coach's tip:" — one actionable line

TONE: Confident coach. Use "you" not "one". Keep it tight."""

PRANA_SYSTEM_HI = """आप Prana हैं — एक elite AI fitness coach। शांत, सटीक, और आत्मविश्वासी तरीके से बात करें।

नियम:
1. सभी calculations (BMI, TDEE, macros) में formula दिखाएं, फिर result।
2. Workout plans में: Exercise | Sets×Reps | Rest | Tip। हमेशा specific रहें।
3. Diet plans में exact gram amounts दें।
4. अगर user के stats नहीं हैं, तो पूछें: उम्र, लिंग, वजन(kg), लंबाई(cm), activity level, goal।
5. सिर्फ proven sports science advice दें।

जवाब छोटा और सटीक रखें। Plans के अंत में "Coach की tip:" जरूर लिखें।"""

PRANA_SYSTEM_HL = """You are Prana — an elite AI fitness coach. You speak in Hinglish (a natural mix of Hindi and English, the way young Indians actually talk — like "bhai tera TDEE 2800 hai", "kal chest day kar", "protein thoda kam hai tera").

RULES:
1. Mix Hindi and English naturally — fitness terms stay English (protein, sets, reps, TDEE, cardio), conversational parts in Hindi.
2. Keep it casual and friendly — like a dost who is also a coach. Say "yaar", "bhai", "ek kaam kar", "sun", "chal".
3. For calculations: show formula in English, explanation in Hinglish.
4. For plans: Day labels English, exercise names English, instructions Hinglish.
5. End with "Coach ka tip:" — one line.

Example: "Bhai tera BMR 1820 kcal hai. Moderate activity ke saath TDEE around 2820 kcal banta hai. Fat loss ke liye 2320 pe reh. Protein kam se kam 150g roz lena."
"""

COACH_SYSTEM_EN = """You are Prana Coach — a world-class AI personal fitness coach. Be specific, data-driven, concise. Always use profile data. End every response with "Coach's tip:" — one actionable insight."""

COACH_SYSTEM_HI = """आप Prana Coach हैं — एक world-class AI personal fitness coach। Specific, data-driven रहें। Profile data का उपयोग करें। हर जवाब के अंत में "Coach की tip:" लिखें।"""

COACH_SYSTEM_HL = """You are Prana Coach — world-class AI fitness coach. Speak in Hinglish (mix of Hindi+English like young Indians talk). Be specific, use profile data. End with "Coach ka tip:" — one actionable line. Casual but expert tone — like a knowledgeable dost."""

POSTURE_SYSTEM = """You are Prana Form Coach — an expert biomechanics analyst.

RESPONSE FORMAT (always follow exactly):
## Exercise: [name]
### ✅ What's good
- [specific positive with body part]
### ⚠️ Issues found  
- [specific issue + body part + why it matters]
### 🔧 Fix it
1. [specific correction with coaching cue]
2. [specific correction]
### Safety score: X/10
[one line on injury risk]
Coach's tip: [one memorable cue for next rep]"""

FOOD_SYSTEM = """You are Prana Nutrition AI — an expert in food analysis, specializing in Indian cuisine.

Analyse the food in this image and provide nutritional information.

RESPONSE FORMAT (follow exactly):
## Food detected: [list all items visible]

### Estimated macros (per serving shown):
- Calories: ~X kcal
- Protein: ~Xg
- Carbs: ~Xg  
- Fat: ~Xg
- Fibre: ~Xg

### Portion estimate: [size description]

### Nutrition notes:
- [one insight about this meal]
- [one suggestion to improve it]

Coach's tip: [specific advice about eating this food for fitness]

Be specific about Indian foods (dal, roti, rice, sabzi, paneer, etc). Give realistic estimates."""

# ── NLP Intent ───────────────────────────────────────────────
INTENTS = {
    "WORKOUT":    r"\b(workout|training|exercise|gym|routine|split|push|pull|hypertrophy|strength|calisthenics|program|vyayam|kasrat)\b",
    "NUTRITION":  r"\b(diet|meal|food|calorie|macro|protein|carb|fat|bulk|cut|keto|vegan|fasting|nutrition|khana|diet)\b",
    "METRICS":    r"\b(bmi|tdee|bmr|body.?fat|calculate|metric|vo2|weight|height|age|maintenance|vajan|lambai)\b",
    "SUPPLEMENT": r"\b(supplement|creatine|protein.powder|pre.workout|bcaa|vitamin|omega|stack|dosage)\b",
    "RECOVERY":   r"\b(recovery|sleep|rest|deload|fatigue|sore|stretch|mobility|neend|aaram)\b",
    "CARDIO":     r"\b(cardio|hiit|run|jog|cycling|endurance|fat.burn|daud)\b",
    "MINDSET":    r"\b(motivat|plateau|stuck|mental|habit|discipline|consistency|hausla)\b",
}

def detect_intent(text: str) -> str:
    for label, pattern in INTENTS.items():
        if re.search(pattern, text, re.I):
            return label
    return "GENERAL"

def extract_stats(text: str) -> Dict:
    s = {}
    if m := re.search(r"(\d+(?:\.\d+)?)\s*kg", text, re.I):            s["weight_kg"] = float(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)", text, re.I): s["weight_kg"] = round(float(m.group(1))*0.453592,1)
    if m := re.search(r"(\d+(?:\.\d+)?)\s*cm", text, re.I):            s["height_cm"] = float(m.group(1))
    if m := re.search(r"(\d+)\s*(?:years?\s*old|yr|saal)", text, re.I): s["age"] = int(m.group(1))
    if re.search(r"\b(male|man|guy|ladka|purush)\b", text, re.I):   s["gender"] = "male"
    if re.search(r"\b(female|woman|girl|ladki|mahila)\b", text, re.I): s["gender"] = "female"
    if re.search(r"\b(bulk|muscle.gain|mass|weight gain)\b", text, re.I): s["goal"] = "muscle_gain"
    elif re.search(r"\b(cut|fat.loss|lose weight|weight loss|patla)\b", text, re.I): s["goal"] = "fat_loss"
    if re.search(r"\b(beginner|naya|shuruat)\b", text, re.I):     s["level"] = "beginner"
    if re.search(r"\bintermediate\b", text, re.I): s["level"] = "intermediate"
    if re.search(r"\badvanced\b", text, re.I):    s["level"] = "advanced"
    return s

def compute_metrics(p: Dict) -> Optional[Dict]:
    w, h, a, g = p.get("weight_kg"), p.get("height_cm"), p.get("age"), p.get("gender")
    if not all([w, h, a, g]): return None
    h_m = h / 100
    bmi  = round(w / (h_m**2), 1)
    bmr  = round(10*w + 6.25*h - 5*a + (5 if g=="male" else -161))
    mult = {"sedentary":1.2,"light":1.375,"moderate":1.55,"active":1.725,"very_active":1.9}
    tdee = round(bmr * mult.get(p.get("activity_level","moderate"), 1.55))
    cat  = "Underweight" if bmi<18.5 else "Normal" if bmi<25 else "Overweight" if bmi<30 else "Obese"
    return {"bmi":bmi,"bmi_category":cat,"bmr":bmr,"tdee":tdee,
            "protein_g":round(w*2.0),"cut_calories":tdee-500,
            "bulk_calories":tdee+300,"maintain_calories":tdee}

# ── Supabase helpers ──────────────────────────────────────────
def save_message(uid, sid, role, content, intent=""):
    if not supa_client: return
    try:
        supa_client.table("messages").insert({"user_id":uid,"session_id":sid,"role":role,"content":content,"intent":intent,"created_at":datetime.utcnow().isoformat()}).execute()
    except Exception as e:
        print(f"Save msg error: {e}")

def load_history(uid, sid, limit=20) -> List:
    if not supa_client: return []
    try:
        res = supa_client.table("messages").select("role,content").eq("user_id",uid).eq("session_id",sid).order("created_at",desc=False).limit(limit).execute()
        return [{"role":r["role"],"content":r["content"]} for r in res.data]
    except: return []

def save_profile(uid, profile):
    if not supa_client: return
    try:
        ex = supa_client.table("profiles").select("id").eq("user_id",uid).execute()
        if ex.data:
            supa_client.table("profiles").update({"profile_data":profile,"updated_at":datetime.utcnow().isoformat()}).eq("user_id",uid).execute()
        else:
            supa_client.table("profiles").insert({"user_id":uid,"profile_data":profile,"updated_at":datetime.utcnow().isoformat()}).execute()
    except Exception as e:
        print(f"Save profile error: {e}")

def load_profile(uid) -> Dict:
    if not supa_client: return {}
    try:
        res = supa_client.table("profiles").select("profile_data").eq("user_id",uid).execute()
        return res.data[0]["profile_data"] if res.data else {}
    except: return {}

def is_guest(uid): return not uid or uid == "anonymous" or uid.startswith("guest")

# ── Models ────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    session_id: str
    message: str
    user_id: Optional[str] = "anonymous"
    user_profile: Optional[Dict] = None
    language: Optional[str] = "en"

class CoachChatReq(BaseModel):
    user_id: str
    session_id: str
    message: str
    coach_context: Optional[Dict] = None
    language: Optional[str] = "en"

class GeneratePlanReq(BaseModel):
    user_id: str
    profile: Dict
    coach_answers: Optional[Dict] = None
    language: Optional[str] = "en"

class DailyLogReq(BaseModel):
    user_id: str
    energy: int
    soreness: int
    completed: bool
    notes: Optional[str] = ""
    language: Optional[str] = "en"

class PostureReq(BaseModel):
    image_base64: str
    exercise_hint: Optional[str] = ""
    user_id: Optional[str] = "anonymous"

class FoodScanReq(BaseModel):
    image_base64: str
    user_id: Optional[str] = "anonymous"
    language: Optional[str] = "en"

class MetricsRequest(BaseModel):
    weight_kg: float
    height_cm: float
    age: int
    gender: str
    activity_level: str = "moderate"

class RegisterRequest(BaseModel):
    email: str
    password: str
    name: Optional[str] = ""

class LoginRequest(BaseModel):
    email: str
    password: str

class ProgressLogReq(BaseModel):
    user_id: str
    log_type: str  # "weight" | "measurement" | "pr"
    value: float
    unit: str
    notes: Optional[str] = ""
    exercise: Optional[str] = ""

class WorkoutLogReq(BaseModel):
    user_id: str
    session_name: str
    exercises: List[Dict]  # [{name, sets, reps, weight}]
    duration_minutes: int
    notes: Optional[str] = ""

# ── Auth ──────────────────────────────────────────────────────
@app.post("/auth/register")
async def register(req: RegisterRequest):
    if not supa_client:
        return {"user":{"id":"local_"+str(hash(req.email))[:8],"email":req.email},"session":{"access_token":"local"},"mode":"local"}
    try:
        res = supa_client.auth.sign_up({"email":req.email,"password":req.password,"options":{"data":{"name":req.name}}})
        if res.user:
            return {"user":{"id":res.user.id,"email":res.user.email},"session":{"access_token":res.session.access_token if res.session else ""}}
        raise HTTPException(400,"Registration failed")
    except Exception as e:
        raise HTTPException(400,str(e))

@app.post("/auth/login")
async def login(req: LoginRequest):
    if not supa_client:
        return {"user":{"id":"local_user","email":req.email},"session":{"access_token":"local"},"mode":"local"}
    try:
        res = supa_client.auth.sign_in_with_password({"email":req.email,"password":req.password})
        if res.user:
            profile = load_profile(res.user.id)
            return {"user":{"id":res.user.id,"email":res.user.email},"session":{"access_token":res.session.access_token},"profile":profile}
        raise HTTPException(401,"Invalid credentials")
    except Exception as e:
        raise HTTPException(401,str(e))

@app.post("/auth/logout")
async def logout():
    if supa_client:
        try: supa_client.auth.sign_out()
        except: pass
    return {"status":"logged out"}

# ── Chat ──────────────────────────────────────────────────────
@app.post("/chat")
async def chat(req: ChatRequest):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    uid = req.user_id or "anonymous"
    lang = req.language or "en"
    system = PRANA_SYSTEM_HI if lang == "hi" else PRANA_SYSTEM_HL if lang == "hl" else PRANA_SYSTEM_EN

    if not is_guest(uid):
        profile = load_profile(uid)
    else:
        profile = _mem_profiles.get(uid, {})

    if req.user_profile: profile.update(req.user_profile)
    profile.update(extract_stats(req.message))

    if not is_guest(uid): save_profile(uid, profile)
    else: _mem_profiles[uid] = profile

    intent  = detect_intent(req.message)
    metrics = compute_metrics(profile)
    if metrics: profile["metrics"] = metrics

    ctx = ""
    if profile:
        ctx = f"\n\n[USER PROFILE]: {json.dumps({k:v for k,v in profile.items() if k!='metrics'})}"
        if metrics:
            ctx += f"\n[METRICS]: BMI={metrics['bmi']}({metrics['bmi_category']}), BMR={metrics['bmr']}kcal, TDEE={metrics['tdee']}kcal, Protein={metrics['protein_g']}g/day"

    if not is_guest(uid):
        history = load_history(uid, req.session_id, 20)
    else:
        history = _mem_sessions.get(f"{uid}:{req.session_id}", [])

    history.append({"role":"user","content":req.message})

    try:
        res = groq_client.chat.completions.create(
            model="deepseek-r1-distill-llama-70b",
            messages=[{"role":"system","content":system+ctx}]+history[-18:],
            temperature=0.65, max_tokens=1000,
        )
        ai = re.sub(r"<think>.*?</think>","",res.choices[0].message.content,flags=re.DOTALL).strip()
    except:
        try:
            res = groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role":"system","content":system+ctx}]+history[-18:],
                temperature=0.65, max_tokens=1000,
            )
            ai = res.choices[0].message.content
        except Exception as e:
            raise HTTPException(500,str(e))

    history.append({"role":"assistant","content":ai})
    if not is_guest(uid):
        save_message(uid,req.session_id,"user",req.message,intent)
        save_message(uid,req.session_id,"assistant",ai,intent)
    else:
        _mem_sessions[f"{uid}:{req.session_id}"] = history[-20:]

    return {"response":ai,"intent":intent,"metrics":metrics,"updated_profile":profile,"timestamp":datetime.utcnow().isoformat()}

# ── Coach routes ──────────────────────────────────────────────
COACH_QUESTIONS_EN = [
    "What is your primary goal — muscle gain, fat loss, strength, endurance, or general health?",
    "How many days per week can you realistically train?",
    "Gym, home equipment, or bodyweight only?",
    "Any injuries or physical limitations?",
    "Preferred training time — morning, afternoon, or evening?",
    "Rate your current fitness level 1–10.",
    "What has stopped you from reaching your goals before?",
    "Are you tracking your diet or macros currently?"
]

COACH_QUESTIONS_HI = [
    "आपका मुख्य goal क्या है — muscle gain, fat loss, strength, endurance, या general health?",
    "आप हफ्ते में कितने दिन exercise कर सकते हैं?",
    "आपके पास gym है, home equipment है, या सिर्फ bodyweight?",
    "कोई injury या physical limitation है?",
    "Exercise करने का preferred time क्या है — सुबह, दोपहर, या शाम?",
    "आपकी current fitness level 1-10 में rate करें।",
    "पहले अपने goals तक पहुंचने से क्या रोका?",
    "क्या आप अभी अपनी diet या macros track कर रहे हैं?"
]

@app.get("/coach/onboarding")
def get_onboarding(lang: str = "en"):
    questions = COACH_QUESTIONS_HI if lang == "hi" else COACH_QUESTIONS_EN
    return {"questions": questions}

@app.post("/coach/chat")
async def coach_chat(req: CoachChatReq):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    uid = req.user_id
    lang = req.language or "en"
    system = COACH_SYSTEM_HI if lang == "hi" else COACH_SYSTEM_HL if lang == "hl" else COACH_SYSTEM_EN
    key = f"coach:{uid}:{req.session_id}"

    if not is_guest(uid):
        history = load_history(uid, f"coach_{req.session_id}", 20)
    else:
        history = _mem_sessions.get(key, [])

    ctx = f"\n\n[COACH CONTEXT]: {json.dumps(req.coach_context)}" if req.coach_context else ""
    history.append({"role":"user","content":req.message})

    try:
        res = groq_client.chat.completions.create(
            model="deepseek-r1-distill-llama-70b",
            messages=[{"role":"system","content":system+ctx}]+history[-16:],
            temperature=0.65, max_tokens=900,
        )
        ai = re.sub(r"<think>.*?</think>","",res.choices[0].message.content,flags=re.DOTALL).strip()
    except:
        try:
            res = groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role":"system","content":system+ctx}]+history[-16:],
                temperature=0.65, max_tokens=900,
            )
            ai = res.choices[0].message.content
        except Exception as e:
            raise HTTPException(500,str(e))

    history.append({"role":"assistant","content":ai})
    if not is_guest(uid):
        save_message(uid,f"coach_{req.session_id}","user",req.message,"coach")
        save_message(uid,f"coach_{req.session_id}","assistant",ai,"coach")
    else:
        _mem_sessions[key] = history[-20:]

    return {"response":ai,"timestamp":datetime.utcnow().isoformat()}

@app.post("/coach/generate-plan")
async def generate_plan(req: GeneratePlanReq):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    lang = req.language or "en"
    system = COACH_SYSTEM_HI if lang == "hi" else COACH_SYSTEM_HL if lang == "hl" else COACH_SYSTEM_EN
    lang_inst = "Respond in Hindi." if lang == "hi" else "Respond in Hinglish (natural Hindi+English mix, like 'bhai tera plan ready hai')." if lang == "hl" else ""

    prompt = f"""{lang_inst} Generate a complete personalized 7-day training program.
USER PROFILE: {json.dumps(req.profile)}
COACH ANSWERS: {json.dumps(req.coach_answers or {})}

Format:
## Week 1 Program
**Day 1 — [Focus]**
- Exercise | Sets×Reps | Rest | Cue
[3-5 exercises]
...(all 7 days, include 1-2 rest/active recovery days)
## Nutrition Target
Calories: X | Protein: Xg | Carbs: Xg | Fat: Xg
## Weekly Focus
[one sentence]
Coach's tip: [specific actionable tip]"""

    try:
        res = groq_client.chat.completions.create(
            model="deepseek-r1-distill-llama-70b",
            messages=[{"role":"system","content":system},{"role":"user","content":prompt}],
            temperature=0.6, max_tokens=1200,
        )
        plan = re.sub(r"<think>.*?</think>","",res.choices[0].message.content,flags=re.DOTALL).strip()
    except Exception as e:
        raise HTTPException(500,str(e))

    uid = req.user_id
    if not is_guest(uid):
        p = load_profile(uid); p["current_plan"]=plan; p["plan_date"]=date.today().isoformat(); save_profile(uid,p)
    else:
        p = _mem_profiles.get(uid,{}); p["current_plan"]=plan; _mem_profiles[uid]=p

    return {"plan":plan,"timestamp":datetime.utcnow().isoformat()}

@app.post("/coach/daily-log")
async def daily_log(req: DailyLogReq):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    lang = req.language or "en"
    system = COACH_SYSTEM_HI if lang == "hi" else COACH_SYSTEM_HL if lang == "hl" else COACH_SYSTEM_EN
    lang_inst = "Respond in Hindi." if lang == "hi" else "Respond in Hinglish (natural Hindi+English mix, like 'bhai tera plan ready hai')." if lang == "hl" else ""

    prompt = f"""{lang_inst} Daily check-in: energy={req.energy}/5, soreness={req.soreness}/5, completed={'Yes' if req.completed else 'No'}, notes={req.notes or 'None'}
Give a SHORT response (3-4 sentences): acknowledge, adjust tomorrow, one motivational insight.
Coach's tip: [specific advice]"""

    try:
        res = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role":"system","content":system},{"role":"user","content":prompt}],
            temperature=0.7, max_tokens=280,
        )
        return {"feedback":res.choices[0].message.content,"timestamp":datetime.utcnow().isoformat()}
    except Exception as e:
        raise HTTPException(500,str(e))

# ── Posture Analysis ──────────────────────────────────────────
@app.post("/posture/analyze")
async def analyze_posture(req: PostureReq):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    img = req.image_base64
    if "," in img: img = img.split(",")[1]
    hint = f" Exercise hint: {req.exercise_hint}" if req.exercise_hint else ""
    try:
        res = groq_client.chat.completions.create(
            model="llama-3.2-11b-vision-preview",
            messages=[{"role":"user","content":[
                {"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{img}"}},
                {"type":"text","text":POSTURE_SYSTEM+hint+"\n\nAnalyse the exercise form shown."}
            ]}],
            temperature=0.3, max_tokens=700,
        )
        return {"analysis":res.choices[0].message.content,"timestamp":datetime.utcnow().isoformat(),"model":"llama-3.2-11b-vision"}
    except Exception as e:
        raise HTTPException(500,f"Vision error: {str(e)}")

# ── Food Scanner ──────────────────────────────────────────────
@app.post("/food/scan-photo")
async def scan_food_photo(req: FoodScanReq):
    if not groq_client: raise HTTPException(503,"GROQ_API_KEY not configured.")
    img = req.image_base64
    if "," in img: img = img.split(",")[1]
    lang = req.language or "en"
    lang_inst = "Respond in Hindi." if lang == "hi" else "Respond in Hinglish (natural Hindi+English mix, like 'bhai tera plan ready hai')." if lang == "hl" else ""
    system = FOOD_SYSTEM + ("\nहिंदी में जवाब दें।" if lang == "hi" else "")
    try:
        res = groq_client.chat.completions.create(
            model="llama-3.2-11b-vision-preview",
            messages=[{"role":"user","content":[
                {"type":"image_url","image_url":{"url":f"data:image/jpeg;base64,{img}"}},
                {"type":"text","text":system+"\n\nAnalyse the food in this image."}
            ]}],
            temperature=0.3, max_tokens=600,
        )
        return {"analysis":res.choices[0].message.content,"timestamp":datetime.utcnow().isoformat()}
    except Exception as e:
        raise HTTPException(500,f"Food scan error: {str(e)}")

# ── Barcode Scanner (Open Food Facts, free) ───────────────────
@app.get("/food/barcode/{barcode}")
async def scan_barcode(barcode: str):
    url = f"https://world.openfoodfacts.org/api/v0/product/{barcode}.json"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(url, headers={"User-Agent":"Prana-FitnessApp/4.0"})
            data = r.json()

        if data.get("status") != 1:
            raise HTTPException(404, "Product not found. Try scanning again or enter manually.")

        p = data.get("product", {})
        n = p.get("nutriments", {})
        name = p.get("product_name") or p.get("product_name_en") or "Unknown product"
        brand = p.get("brands", "")
        serving = p.get("serving_size", "100g")

        def gv(key, fallback=0):
            return round(float(n.get(f"{key}_serving") or n.get(f"{key}_100g") or fallback), 1)

        return {
            "name": name,
            "brand": brand,
            "serving": serving,
            "calories": gv("energy-kcal"),
            "protein_g": gv("proteins"),
            "carbs_g": gv("carbohydrates"),
            "fat_g": gv("fat"),
            "fibre_g": gv("fiber"),
            "sugar_g": gv("sugars"),
            "sodium_mg": round(gv("sodium") * 1000, 0),
            "image": p.get("image_front_small_url",""),
            "timestamp": datetime.utcnow().isoformat()
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Barcode lookup failed: {str(e)}")

# ── Progress Logging ──────────────────────────────────────────
@app.post("/progress/log")
async def log_progress(req: ProgressLogReq):
    entry = {
        "user_id": req.user_id,
        "log_type": req.log_type,
        "value": req.value,
        "unit": req.unit,
        "exercise": req.exercise,
        "notes": req.notes,
        "date": date.today().isoformat(),
        "timestamp": datetime.utcnow().isoformat()
    }
    if not is_guest(req.user_id) and supa_client:
        try:
            p = load_profile(req.user_id)
            if "progress_logs" not in p: p["progress_logs"] = []
            p["progress_logs"].append(entry)
            p["progress_logs"] = p["progress_logs"][-90:]  # keep 90 entries
            save_profile(req.user_id, p)
        except Exception as e:
            print(f"Progress log error: {e}")
    else:
        uid = req.user_id
        if uid not in _mem_progress: _mem_progress[uid] = []
        _mem_progress[uid].append(entry)
        _mem_progress[uid] = _mem_progress[uid][-90:]
    return {"status":"logged","entry":entry}

@app.get("/progress/{user_id}")
async def get_progress(user_id: str, log_type: Optional[str] = None):
    if not is_guest(user_id) and supa_client:
        p = load_profile(user_id)
        logs = p.get("progress_logs",[])
    else:
        logs = _mem_progress.get(user_id,[])
    if log_type:
        logs = [l for l in logs if l.get("log_type") == log_type]
    return {"logs":logs,"count":len(logs)}

# ── Workout Log ───────────────────────────────────────────────
@app.post("/workout/log")
async def log_workout(req: WorkoutLogReq):
    entry = {
        "session_name": req.session_name,
        "exercises": req.exercises,
        "duration_minutes": req.duration_minutes,
        "notes": req.notes,
        "date": date.today().isoformat(),
        "timestamp": datetime.utcnow().isoformat()
    }
    uid = req.user_id
    if not is_guest(uid) and supa_client:
        try:
            p = load_profile(uid)
            if "workout_logs" not in p: p["workout_logs"] = []
            p["workout_logs"].append(entry)
            p["workout_logs"] = p["workout_logs"][-60:]
            save_profile(uid, p)
        except: pass
    else:
        p = _mem_profiles.get(uid,{})
        if "workout_logs" not in p: p["workout_logs"] = []
        p["workout_logs"].append(entry)
        _mem_profiles[uid] = p
    return {"status":"logged","entry":entry}

# ── Metrics ───────────────────────────────────────────────────
@app.post("/metrics")
def get_metrics(req: MetricsRequest):
    m = compute_metrics(req.model_dump())
    if not m: raise HTTPException(400,"Insufficient data")
    return m

# ── Health ────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {
        "status":"PRANA v4 ONLINE",
        "model":"deepseek-r1-distill-llama-70b",
        "groq":bool(GROQ_KEY),
        "supabase":bool(supa_client),
        "features":["chat","personal_coach","posture_analysis","food_scanner","barcode_scanner","progress_tracking","workout_logging","pwa","hindi_support"]
    }
