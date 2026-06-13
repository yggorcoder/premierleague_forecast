import sqlite3

c = sqlite3.connect("data/brasileirao.db")
print("2025 status:", c.execute(
    "SELECT status, COUNT(1) FROM partidas WHERE competicao='EPL' AND temporada=2025 GROUP BY status"
).fetchall())
print("sample:", c.execute(
    "SELECT id_partida, rodada, data_jogo, status FROM partidas WHERE competicao='EPL' AND temporada=2025 ORDER BY data_jogo DESC LIMIT 5"
).fetchall())
c.close()
