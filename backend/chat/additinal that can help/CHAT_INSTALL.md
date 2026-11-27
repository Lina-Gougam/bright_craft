# Chat: where each file goes (your real repo layout)

| File I gave you | Put it here | Notes |
|---|---|---|
| `chatApi.ts` | `frontend/src/api/chatApi.ts` | next to `client.ts`; uses relative `/api/...` so your Vite proxy works |
| `ChatDrawer.tsx` | `frontend/src/components/ChatDrawer.tsx` | create the `components` folder if it does not exist |
| `ChatDrawer.css` | `frontend/src/components/ChatDrawer.css` | |
| `chat.py` | `backend/app/api/chat.py` | next to `health.py`, `incidents.py`, ... |
| `suggestions.py` | `backend/chat/suggestions.py` | inside your chat package |
| `test_chat_api.py` | `backend/tests/test_chat_api.py` | |
| `ChatDrawer.test.tsx` | skip for now | your frontend has no test tools installed |
| `check_chat_state.py` | do not commit (delete it) | it was only a diagnostic |

## 4 small edits in existing files

1. `backend/app/main.py`: add next to the other imports and `include_router` lines
```python
from app.api.chat import router as chat_router
...
app.include_router(chat_router, prefix=settings.api_prefix, tags=["Chat"])
```
2. `frontend/src/App.tsx`: add `import ChatDrawer from "./components/ChatDrawer";` at the top and `<ChatDrawer />` once
   inside the returned JSX (anywhere; it floats at the bottom right).
3. `docs/API_CONTRACT.md`: replace the `POST /api/chat` line with
   `POST /api/chat`: read-only assistant. Body `{question, language?: "fr"|"en"}`. Response `{answer, evidence: [{source, fields}], refused, intent, language, suggestions}`.
   Add `GET /api/chat/suggestions?language=` returning `{suggestions: [...]}`.
   (The old line mentioned `tool_calls` and `citations`, which the code does not return.)
4. Nothing else. No new Python or npm packages are needed.

## Check it works
```powershell
cd backend
C:\Users\pc\anaconda3\python.exe -m pytest tests\test_chat_api.py -v
C:\Users\pc\anaconda3\python.exe -m pytest -q          # the whole suite
cd ..\frontend
npm run build ; npm run lint
```
Then start both servers (`make run`, or uvicorn on port 8000 and `npm run dev`), open http://localhost:5173 and click
"Ask the dashboard".

## The database
Your machine has no `data/processed/satim.db`. Without it the chat answers "The data is not available yet".
Put the database there (the satim_database.zip you gave me contains it) or run `make ai` then `make pipeline`.
