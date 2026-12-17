from pydantic import BaseModel, Field


class ContainerCreate(BaseModel):
    code: str = Field(
        ..., min_length=1, max_length=30, examples=["CONT-RIMAC-01"]
    )

    name: str = Field(
        ..., min_length=1, max_length=120, examples=["Acopio Alameda de los Descalzos"]
    )

    address: str = Field(
        ..., min_length=1, max_length=200, examples=["Jr. Atahualpa cdra. 2, Rímac"]
    )

    latitude: float = Field(
        ..., ge=-90.0, le=90.0, examples=[-12.0365]
    )

    longitude: float = Field(
        ..., ge=-180.0, le=180.0, examples=[-77.0241]
    )

    capacity_kg: float = Field(default=150.0, gt=0)

    report_threshold: int | None = Field(default=None, strict=True, ge=1, le=50)


class ContainerResponse(BaseModel):
    id: int
    code: str
    name: str
    address: str
    latitude: float
    longitude: float
    status: str
    current_reports_count: int
    capacity_kg: float
    report_threshold: int | None = Field(default=None, strict=True, ge=1, le=50)

    class Config:
        from_attributes = True


class ContainerUpdate(BaseModel):
    name: str = Field(
        ..., min_length=1, max_length=120
    )

    address: str = Field(
        ..., min_length=1, max_length=200
    )

    latitude: float = Field(
        ..., ge=-90.0, le=90.0
    )

    longitude: float = Field(
        ..., ge=-180.0, le=180.0
    )

    capacity_kg: float = Field(
        ..., gt=0
    )

    report_threshold: int | None = Field(default=None, strict=True, ge=1, le=50)


class ContainerThresholdUpdate(BaseModel):
    report_threshold: int | None = Field(strict=True, ge=1, le=50)

