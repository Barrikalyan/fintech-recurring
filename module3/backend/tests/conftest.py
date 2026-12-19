import os


# API tests call drop_all() on the configured engine; keep that engine in memory.
os.environ["DATABASE_URL"] = "sqlite://"
