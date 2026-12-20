# MLflow server plus the Postgres driver the image lacks. Version pinned to the
# project's lockfile (psycopg 3.3.10) so the server and app use one driver.
FROM ghcr.io/mlflow/mlflow:v3.18.2
RUN pip install --no-cache-dir "psycopg[binary]==3.3.10"
