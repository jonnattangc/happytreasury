from dataclasses import dataclass, asdict
from datetime import datetime

ABONO = 'abono'   # entra dinero: corresponde a Trx recibida
CARGO = 'cargo'   # sale dinero: corresponde a Trx enviada

# Categoría del movimiento: las transferencias se concilian contra Trx; la ganancia diaria
# (rentabilidad de la cuenta) no tiene Trx propia y se suma en una Trx mensual.
TRANSFERENCIA = 'transferencia'
GANANCIA = 'ganancia'


@dataclass
class Movimiento:
    linea: int
    fecha: datetime
    tiene_hora: bool
    monto: int
    tipo: str | None
    rut: str | None
    descripcion: str
    contraparte: str | None = None
    categoria: str = TRANSFERENCIA

    def a_dict(self) -> dict:
        datos = asdict(self)
        datos['fecha'] = self.fecha.isoformat(sep=' ') if self.tiene_hora else self.fecha.date().isoformat()
        return datos
