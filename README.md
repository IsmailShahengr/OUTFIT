<<<<<<< HEAD
# ThreadWise — AI Dressing Stylist Agent

A student-friendly AI outfit colour assistant built with **Python, FastAPI, Groq API and HTML/CSS/JavaScript**.

It follows the supplied PRD:
- Shirt, pants and jacket colour selectors.
- Choose 1–3 colours in each category.
- Formal, Casual and Smart Casual.
- Generate and evaluate every possible combination (maximum 27).
- Show the top 5 recommendations, relative scores and explanations.
- ReAct-style tool calling with a hard maximum of 5 tool-execution steps.
- Show tool names, reasons, results and status.
- Send chat history with every chat request.
- Keep the Groq API key on the backend.

## 1. Requirements

- Python 3.10 or newer (Python 3.12 is a good choice).
- A Groq account and API key: https://console.groq.com/keys
- Internet connection for Groq API requests.

The configured model is `openai/gpt-oss-120b`. Groq's current model page lists this model and tool use support. If Groq changes availability or access for your account, check:
- https://console.groq.com/docs/model/openai/gpt-oss-120b
- https://console.groq.com/docs/tool-use/local-tool-calling

## 2. Folder structure

```text
dressing_stylist_agent/
├── main.py
├── app/
│   ├── __init__.py
│   └── main.py
├── prompts/
│   └── system_prompt.txt
├── static/
│   └── index.html
├── .env                 # create this yourself; never upload it
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## 3. Run locally (Windows)

Open PowerShell or Command Prompt inside the project folder.

### Step A — Create a virtual environment

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### Step B — Install packages

```powershell
python -m pip install -r requirements.txt
```

### Step C — Create your `.env`

Copy `.env.example` and rename the copy to `.env`.

Put your real Groq key in `.env`:

```env
GROQ_API_KEY=gsk_your_real_key_here
GROQ_MODEL=openai/gpt-oss-120b
```

Do not paste the key into `static/index.html`, JavaScript, GitHub, or this README.

### Step D — Start the server

```powershell
uvicorn main:app --reload
```

Open http://127.0.0.1:8000 in your browser.

API health check: http://127.0.0.1:8000/api/health

## 4. How the agent works (simple explanation)

1. The browser sends your message, selected colours and recent chat history to FastAPI.
2. FastAPI checks the selections and creates every combination using Python.
3. The Groq model receives the system prompt and the available tool descriptions.
4. The model can request local tools. Python runs the requested tool and sends its result back to Groq.
5. This ReAct-style loop can execute no more than five tool calls per request.
6. The final response and tool activity are returned to the browser.

### The three local tools

| Tool | What it does |
|---|---|
| `color_harmony_guide` | Gives basic colour relationship guidance. |
| `outfit_combination_checker` | Scores and ranks every supplied outfit combination. |
| `occasion_outfit_guide` | Gives guidance for Formal, Casual or Smart Casual. |

These are Python functions in your own application. They do not need separate paid APIs. The scores are simple styling heuristics and should not be treated as scientific fashion measurements.

If the model does not call the combination checker, the backend runs a deterministic fallback so that all selected combinations are still evaluated.

## 5. Three test questions

1. **Formal:** Select Shirt: White, Blue, Black; Pants: Black, Grey, Navy; Jacket: Brown, Grey, Navy. Choose Formal. Click Generate. Expected: 27 combinations evaluated.
2. **Casual:** Select Shirt: White; Pants: Black; Jacket: Navy. Choose Casual. Click Generate. Expected: exactly 1 combination.
3. **Smart Casual:** Select Shirt: White, Blue; Pants: Black; Jacket: Grey, Brown, Navy. Choose Smart Casual. Click Generate. Expected: 6 combinations.

Also try the chat:
- "Can I wear a light blue shirt with charcoal pants?"
- "Explain the difference between formal and smart casual colours."

## 6. API

### `POST /api/chat`

Example outfit request:

```json
{
  "message": "Recommend my best formal outfit combinations.",
  "history": [],
  "shirt_colors": ["White", "Blue"],
  "pants_colors": ["Black", "Grey"],
  "jacket_colors": ["Navy", "Brown"],
  "style": "Formal"
}
```

The response includes:
- `reply`
- `recommendations`
- `total_combinations`
- `evaluated_combinations`
- `tool_calls`
- `steps_used` and `max_steps`
- `model`

### `POST /api/recommend`

Alias for `/api/chat`, included for compatibility with the original product brief.

### `GET /api/health`

Simple status and configured model.

## 7. Deploy to Vercel

Vercel currently supports FastAPI on its Python runtime. The project root `main.py` exports a top-level FastAPI variable named `app`, and `requirements.txt` declares the dependencies.

### Option A — Deploy with GitHub (recommended for students)

1. Create a new **private** GitHub repository.
2. Make sure `.env` is not included. `.gitignore` excludes it.
3. Upload/push this project folder to GitHub.
4. Sign in at https://vercel.com and choose **Add New → Project**.
5. Import your GitHub repository.
6. Keep the project root as the Root Directory.
7. In Project Settings → Environment Variables, add:
   - Name: `GROQ_API_KEY`
   - Value: your real Groq API key
   - Name: `GROQ_MODEL`
   - Value: `openai/gpt-oss-120b`
8. Apply the variables to the environments you intend to use (Production, Preview, Development).
9. Deploy.
10. Open the Vercel URL. Test the home page and `/api/health`.

### Option B — Vercel CLI

Install Node.js first, then:

```bash
npm install -g vercel
vercel login
vercel
```

Add the environment variables in the Vercel dashboard, or use the CLI:

```bash
vercel env add GROQ_API_KEY
vercel env add GROQ_MODEL
```

Deploy to production:

```bash
vercel --prod
```

If you change environment variables, redeploy so the new deployment receives them.

Official Vercel guide: https://vercel.com/docs/frameworks/backend/fastapi

## 8. Troubleshooting

- **"Groq API key is missing"**: check `.env` locally or Vercel Environment Variables online.
- **401 / authentication error**: confirm the key is copied correctly and is active.
- **Model error**: confirm `openai/gpt-oss-120b` is available to your Groq account and check the current Groq model documentation.
- **502 AI service error**: check internet access, Groq status, key permissions and model access.
- **Page not found**: run Uvicorn from the project root, the folder containing `main.py`.
- **Vercel build error**: check that `requirements.txt` and root `main.py` are committed.

## 9. Security notes

- Never commit `.env`.
- Never add the Groq key to frontend JavaScript or HTML.
- Set the key as a Vercel server-side environment variable.
- The browser sends chat history to your own FastAPI backend; the backend validates its size before forwarding it to Groq.
- This starter has no login or database. Conversation history is kept in the browser tab memory and is not permanently stored.

## 10. Important student note

The AI model writes the explanation, while local Python tools do the colour checking and ranking. This design is easier to understand, more predictable, and avoids pretending that a subjective style score is an objective fact.
=======
# OUTFIT
>>>>>>> 2baa41e55d8050f05c21e37eaa071e78ec06d18e
