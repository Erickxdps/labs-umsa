"""El lector del archivo exportado del SSA interpreta bien horarios y nombres."""
from scripts.cargar_reales import ES_LAB, leer_fuente, separar_nombre


def test_lee_todas_las_clases():
    clases = leer_fuente()
    assert len(clases) == 30
    ml = next(c for c in clases if c["sigla"] == "INF-323")
    assert ml["sesiones"] == [([2, 4], "08:00", "10:00", ["LASIN 1", "LASIN 2"])]


def test_horario_con_dos_tramos():
    pp = next(c for c in leer_fuente() if c["sigla"] == "TRA-374" and c["paralelo"] == "A")
    assert pp["sesiones"] == [([3], "20:00", "22:00", ["P1-A1"]), ([6], "08:00", "10:00", ["PB-A2"])]


def test_solo_ambientes_de_laboratorio():
    assert ES_LAB.match("P3-Lab4") and ES_LAB.match("LASIN 3")
    assert not ES_LAB.match("P1-A1") and not ES_LAB.match("AULA 04-02-09 (EDIF. ANTIGUO)")
    assert not ES_LAB.match("PABELLON G")


def test_separar_nombre():
    assert separar_nombre("M.Sc. GROVER ALEX RODRIGUEZ RAMIREZ") == ("M.Sc.", "Grover Alex", "Rodriguez Ramirez")
    assert separar_nombre("Ph.D. HENRY MAMANI CHAVEZ") == ("Ph.D.", "Henry", "Mamani Chavez")
