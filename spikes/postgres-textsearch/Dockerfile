# pgvector on Postgres 18 plus pg_textsearch (PostgreSQL licence) for the keyword spike.
FROM pgvector/pgvector:0.8.7-pg18-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-18-pg-textsearch \
    && rm -rf /var/lib/apt/lists/*

CMD ["postgres", "-c", "shared_preload_libraries=pg_textsearch"]
