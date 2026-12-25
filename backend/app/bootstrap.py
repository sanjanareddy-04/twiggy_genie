from app.database import Base, SessionLocal, engine
from app.import_data import import_dataset
from app import models  # noqa: F401


def main() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        print(import_dataset(db))


if __name__ == "__main__":
    main()
