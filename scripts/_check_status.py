import sqlite3

c = sqlite3.connect("data/brasileirao.db")
print("EPL por temporada/status:")
for r in c.execute(
    "SELECT temporada, status, COUNT(1) FROM partidas "
    "WHERE competicao='EPL' GROUP BY temporada, status ORDER BY temporada, status"
):
    print(r)
print("agendados:", c.execute(
    "SELECT COUNT(1) FROM partidas WHERE competicao='EPL' AND status='agendado'"
).fetchone()[0])
c.close()
