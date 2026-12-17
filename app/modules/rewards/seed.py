from sqlalchemy import select
from app.core.database import SessionLocal
from app.modules.rewards.models import RewardCategory, RewardItem


INITIAL_REWARDS = [
    {
        "code": "REW-ARB-10",
        "name": "Descuento en Arbitrios Municipales (10%)",
        "description": "Cupón municipal de 10% de descuento en arbitrios del distrito del Rímac.",
        "category": RewardCategory.ARBITRIOS.value,
        "points_cost": 200,
        "stock": 50,
    },
    {
        "code": "REW-ECO-PLT",
        "name": "Planta Ornamental del Vivero Municipal",
        "description": "Planta ornamental cultivada en el Vivero Municipal del Rímac.",
        "category": RewardCategory.ECOLOGICO.value,
        "points_cost": 60,
        "stock": 80,
    },
    {
        "code": "REW-CMP-KIT",
        "name": "Kit de Compostaje Urbano",
        "description": "Kit básico domiciliario para compostaje de residuos orgánicos.",
        "category": RewardCategory.COMPOST.value,
        "points_cost": 120,
        "stock": 30,
    },
    {
        "code": "REW-ECO-BAG",
        "name": "Bolsa Ecológica Reutilizable",
        "description": "Bolsa de tela reutilizable oficial EcoSystem Rímac para compras sostenibles.",
        "category": RewardCategory.ECOLOGICO.value,
        "points_cost": 40,
        "stock": 150,
    },
    {
        "code": "REW-TRN-VAL",
        "name": "Vale de Transporte Sostenible",
        "description": "Vale municipal para uso en rutas de transporte público y ciclovías aliadas.",
        "category": RewardCategory.TRANSPORTE.value,
        "points_cost": 90,
        "stock": 100,
    },
    {
        "code": "REW-CUL-TAL",
        "name": "Descuento Estudiantil en Talleres y Cultura Municipal",
        "description": "Acceso preferencial a talleres artísticos y actividades culturales del Rímac.",
        "category": RewardCategory.ECOLOGICO.value,
        "points_cost": 75,
        "stock": 60,
    },
]


def run_seed() -> None:
    db = SessionLocal()
    try:
        for item in INITIAL_REWARDS:
            existing = db.scalar(select(RewardItem).where(RewardItem.code == item["code"]))
            if existing:
                continue
            db.add(
                RewardItem(
                    code=item["code"],
                    name=item["name"],
                    description=item["description"],
                    category=item["category"],
                    points_cost=item["points_cost"],
                    stock=item["stock"],
                    is_active=True,
                )
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    run_seed()
