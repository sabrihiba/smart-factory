from backend.database import (
    MachineRecord,
    create_local_database,
)


def test_create_and_persist_local_machine(tmp_path):
    database_path = tmp_path / "factory.db"
    _, session = create_local_database(
        f"sqlite:///{database_path.as_posix()}"
    )

    record = MachineRecord(
        machine_id="M1",
        payload={
            "machine_id": "M1",
            "name": "Machine fictive",
        },
    )
    session.add(record)
    session.commit()

    loaded = session.get(MachineRecord, "M1")

    assert loaded is not None
    assert loaded.payload["name"] == "Machine fictive"
    session.close()
