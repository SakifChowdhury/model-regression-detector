# Runs the demo, which needs no AI model:  docker build -t regress .  &&  docker run --rm regress
FROM python:3.12-slim
RUN useradd --create-home app
WORKDIR /app
COPY pyproject.toml regress.yaml ./
COPY src src
RUN pip install --no-cache-dir .
COPY prompts prompts
COPY data data
COPY demo demo
RUN mkdir runs && chown app runs
USER app
ENTRYPOINT ["regress"]
CMD ["--settings", "demo/regress.yaml", "check", "--prompt", "reworded"]
