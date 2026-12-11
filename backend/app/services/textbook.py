"""Personal chapters built from indexed observations, with explicit sample sizes."""
import json

from app.config import settings
from app.db.database import db
from app.engine.position_features import NOTE
from app.services import piece_labs, position_atlas
from app.services.analytics import selected_games

CHAPTERS=(
    ("bishops","Мои ошибки слонами","B",("passive_bishop_locked","good_bishop_traded"),"piece_activity","Сравнивайте свободу диагоналей до пешечного хода и после него."),
    ("king","Проблемы с защитой и королём","K",("king_shield_weakened","piece_left_uncoordinated"),"king_attack","Проверяйте пешечное прикрытие, линии к королю и защитников."),
    ("exchanges","Позиционные размены","N",("good_bishop_traded",),"piece_activity","Перед разменом сравнивайте активность оставшихся фигур, структуру и качество полей."),
    ("repertoire","Типовые позиции моего репертуара","P",("center_surrendered","structural_damage"),"structure_first","Узнавайте структуру и изучайте планы, а не только последовательность ходов."),
    ("conversion","Реализация преимущества","R",("missed_open_file","piece_left_uncoordinated"),"balanced","При перевесе улучшайте худшую фигуру и избегайте ненужной контригры."),
    ("quiet","Тихие позиционные улучшения","N",("missed_quiet_improvement","missed_outpost","knight_on_rim_passive"),"piece_activity","Сравнивайте тихие улучшения с активностью и безопасностью фигур."),
)


def get():
    with db() as conn:
        return [{**dict(r),"sections":json.loads(r["sections_json"])} for r in conn.execute("SELECT * FROM textbook_chapters ORDER BY id")]


def rebuild():
    username=settings().username
    labs={p:piece_labs.report(p,username,rated_only=False,min_moves=0) for p in set(c[2] for c in CHAPTERS)}
    chapters=[]
    with db() as conn:
        games=selected_games(conn,username,rated_only=False,min_moves=0)
        own={g["id"]:("white" if g["white"].casefold()==username.casefold() else "black") if username else "" for g in games}
        findings=[dict(r) for r in conn.execute("""SELECT p.*,m.fen,m.san,r.cp_before FROM positional_findings p
            JOIN moves m USING(game_id,ply) JOIN reviews r USING(game_id,ply)
            ORDER BY p.severity DESC,p.game_id,p.ply""") if r["game_id"] in own and (not own[r["game_id"]] or own[r["game_id"]]==r["side"])]
    for slug,title,piece,detectors,preset,plan in CHAPTERS:
        chosen=[r for r in findings if r["detector_id"] in detectors and (slug!="conversion" or (r["cp_before"] or 0)*(1 if r["side"]=="white" else -1)>=150)]
        examples=[]
        used=set()
        for r in chosen:
            if (r["game_id"],r["ply"]) in used: continue
            used.add((r["game_id"],r["ply"]))
            examples.append({k:r[k] for k in ("game_id","ply","fen","san","title","eval_diff_cp","alt_move_san")})
            examples[-1]["evidence"]=json.loads(r["evidence_json"])
            examples[-1]["models"]=position_atlas.search(fen=r["fen"],sources=["master"],preset=preset,limit=2)["items"]
            examples[-1]["exercises"]=position_atlas.search(fen=r["fen"],sources=["puzzle","sparring"],preset=preset,limit=2)["items"]
            if len(examples)>=5: break
        repertoire=[]
        if slug=="repertoire":
            repertoire=position_atlas.search(mode="tags",sources=["repertoire"],limit=5)["items"]
            for item in repertoire:
                item["models"]=position_atlas.search(fen=item["fen_sample"],sources=["master"],preset=preset,limit=2)["items"]
        summary=plan+" Подтверждённых наблюдений: "+str(len(chosen))+". "+labs[piece]["summary"]
        sections=dict(plan=plan,n=len(chosen),lab=labs[piece],examples=examples,repertoire=repertoire,note=NOTE,
                      practice="#training")
        chapters.append((slug,title,piece,summary,position_atlas.dump(sections)))
    with db() as conn:
        conn.executemany("""INSERT INTO textbook_chapters(slug,title,topic_key,summary_md,sections_json) VALUES(?,?,?,?,?)
            ON CONFLICT(slug) DO UPDATE SET title=excluded.title,topic_key=excluded.topic_key,
            summary_md=excluded.summary_md,sections_json=excluded.sections_json,updated_at=CURRENT_TIMESTAMP
            WHERE textbook_chapters.auto_generated=1""",chapters)
    return get()
