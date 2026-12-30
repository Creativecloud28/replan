FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY replan ./replan
RUN useradd --create-home app && mkdir .state && chown app .state
USER app
# The public demo runs without AI. Set REPLAN_MODE=live and GEMINI_API_KEY to use Gemini,
# or REPLAN_MODE=live, REPLAN_PROVIDER=openai and OPENAI_API_KEY to use OpenAI.
ENV REPLAN_MODE=practice
CMD ["python", "-m", "replan.server", "--host", "0.0.0.0"]
