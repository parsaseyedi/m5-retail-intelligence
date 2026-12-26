FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /workspace
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 git && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY src ./src
COPY scripts ./scripts
COPY dbt ./dbt
COPY app ./app
COPY tests ./tests
COPY data/fixtures ./data/fixtures
COPY ci ./ci
COPY .streamlit ./.streamlit
COPY requirements.linux.lock.txt ./
RUN if [ -s requirements.linux.lock.txt ]; then pip install -r requirements.linux.lock.txt; fi \
    && pip install -e '.[dev]' && pip check
RUN mkdir -p artifacts docs/screenshots
EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "app/Home.py", "--server.address=0.0.0.0", "--server.port=8501"]
