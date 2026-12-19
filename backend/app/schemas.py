"""Schémas Pydantic de validation des entrées."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Semestre = Literal["S1", "S2", "S3", "S4", "S5", "S6"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class Indicateurs(BaseModel):
    moyenne: float = Field(ge=0, le=20, description="Moyenne du semestre /20")
    note_min: float = Field(ge=0, le=20)
    nb_echecs: int = Field(ge=0, le=30, description="Nombre de matières < 10")
    absences_total: int = Field(ge=0, le=1000)
    taux_devoirs_moyen: float = Field(ge=0, le=1)
    evolution: float = Field(default=0.0, ge=-20, le=20)

    @model_validator(mode="after")
    def coherence(self):
        if self.note_min > self.moyenne:
            raise ValueError("note_min ne peut pas être supérieure à la moyenne")
        return self


class RisqueRequest(BaseModel):
    etudiant_id: str | None = Field(default=None, pattern=r"^ETU-\d{4}$")
    semestre: Semestre | None = Field(default=None, description="Semestre de référence (défaut : dernier)")
    indicateurs: Indicateurs | None = None

    @model_validator(mode="after")
    def un_seul_mode(self):
        if (self.etudiant_id is None) == (self.indicateurs is None):
            raise ValueError("Fournir soit 'etudiant_id', soit 'indicateurs' (exactement un des deux)")
        return self


class UtilisateurCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=10, max_length=128)
    role: Literal["admin", "responsable", "enseignant"]
    groupes: list[str] = Field(default_factory=list)
