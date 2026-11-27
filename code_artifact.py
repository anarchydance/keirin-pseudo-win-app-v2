import streamlit as st
import re
import pandas as pd
import itertools

st.set_page_config(page_title="競輪 擬似単勝オッズ計算アプリ", layout="centered")

st.title("競輪 擬似単勝オッズ計算アプリ")
st.caption("三連単オッズテキストから、7車立て版「B01」合致判定・フォーメーション買い目・擬似単勝オッズを表示します。")

st.markdown("---")

# --- 7車立て版「B01」設定パラメータ ---
B01_7CAR_CONFIG = {
    "target_cars": 7,
    "valid_axis_cars": {1, 5, 7},
    "min_rank1_odds": 1.1,
    "max_rank1_odds": 1.3,
    "max_trifecta_odds": 10.0,
    "exclude_keywords": ["初特選", "準決勝", "準決", "決勝"],
}


def detect_race_grade_exclusion(text: str):
    """
    テキストからレース名・種目行を抽出し、
    除外レース（初特選・準決勝・決勝）に該当するかを判定する。
    ※「特一般」は一般戦扱いのため除外しない。
    """
    race_line = ""
    for line in text.splitlines():
        clean_line = line.strip()
        if re.search(r"\d{1,2}R\s+", clean_line):
            race_line = clean_line
            break

    matched_kw = [kw for kw in B01_7CAR_CONFIG["exclude_keywords"] if kw in race_line]

    if matched_kw:
        return True, race_line, f"除外レース検出（{', '.join(matched_kw)}）"
    if race_line:
        return False, race_line, "対象レース（予選・一般系）"
    return False, "レース名未検出", "レース名未検出のため対象扱い（必要に応じて手動切替）"


def get_keirin_jp_trifecta_order(first_car: int, total_cars: int):
    """
    KEIRIN.JPの三連単オッズ表（横列×段組）の出現順通りに
    (1着, 2着, 3着) のタプルリストを生成する。
    7車立て: 3列×2段 / 8車立て: 4列+3列 / 9車立て: 4列×2段
    """
    others = [c for c in range(1, total_cars + 1) if c != first_car]
    cols_per_row = 3 if total_cars == 7 else 4
    combs = []
    for start in range(0, len(others), cols_per_row):
        c2_group = others[start : start + cols_per_row]
        c3_lists = [[x for x in others if x != c2] for c2 in c2_group]
        num_rows = len(others) - 1
        for r_idx in range(num_rows):
            for col_idx, c2 in enumerate(c2_group):
                c3 = c3_lists[col_idx][r_idx]
                combs.append((first_car, c2, c3))
    return combs


def build_formations(axis_car: int, bets: list):
    """
    bets: [(c1, c2, c3, odds), ...] （すべて c1 == axis_car）
    余分な買い目も不足も一切生じない最小限のフォーメーション表記に集約する。
    """
    if not bets:
        return []

    pair_to_odds = {(c2, c3): odds for _, c2, c3, odds in bets}
    target_pairs = set(pair_to_odds.keys())

    c2_to_c3s = {}
    for c2, c3 in target_pairs:
        c2_to_c3s.setdefault(c2, set()).add(c3)

    groups = [(frozenset([c2]), frozenset(c3s)) for c2, c3s in sorted(c2_to_c3s.items())]

    # 貪欲法で統合（統合後の直積（同車番除外）が元の2グループと完全一致する場合のみ結合）
    merged = True
    while merged:
        merged = False
        best_i, best_j = -1, -1
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                b_union = groups[i][0] | groups[j][0]
                c_union = groups[i][1] | groups[j][1]
                expanded = {(b, c) for b in b_union for c in c_union if b != c}
                orig_covered = (
                    {(b, c) for b in groups[i][0] for c in groups[i][1] if b != c}
                    | {(b, c) for b in groups[j][0] for c in groups[j][1] if b != c}
                )
                if expanded == orig_covered:
                    best_i, best_j = i, j
                    break
            if best_i != -1:
                break

        if best_i != -1:
            new_group = (
                groups[best_i][0] | groups[best_j][0],
                groups[best_i][1] | groups[best_j][1],
            )
            groups = [
                g for idx, g in enumerate(groups) if idx not in (best_i, best_j)
            ] + [new_group]
            merged = True

    results = []
    for b_set, c_set in sorted(groups, key=lambda g: (min(g[0]), min(g[1]))):
        b_list = sorted(b_set)
        c_list = sorted(c_set)
        covered_pairs = [(b, c) for b in b_list for c in c_list if b != c]
        odds_list = [pair_to_odds[p] for p in covered_pairs]
        b_str = ",".join(map(str, b_list))
        c_str = ",".join(map(str, c_list))
        results.append({
            "フォーメーション": f"{axis_car} - {b_str} - {c_str}",
            "点数": f"{len(covered_pairs)}点",
            "オッズ帯": f"{min(odds_list):.1f}倍 〜 {max(odds_list):.1f}倍"
            if len(odds_list) > 1
            else f"{odds_list[0]:.1f}倍",
        })

    return results


# --- URLパラメーターの取得（ブックマークレット連携用） ---
query_params = st.query_params
default_text = query_params.get("odds_text", "")

st.subheader("📊 オッズテキスト")
pasted_text = st.text_area(
    "オッズテキスト（ブックマークレットから自動入力されます）",
    value=default_text,
    height=150,
    placeholder="ここにコピーしたテキストを貼り付けてください...",
)

if not pasted_text.strip():
    st.info("💡 ブックマークレットを実行するか、テキストを貼り付けてください。")
    st.stop()

# --- テキストの正規化とオッズ抽出 ---
normalized_text = pasted_text.replace("\xa0", " ")
all_odds_raw = re.findall(r"(\d{1,5}\.\d+)", normalized_text)
raw_count = len(all_odds_raw)

# 車番数の自動判定
estimated_cars = 9
if raw_count >= 450:
    estimated_cars = 9
elif raw_count >= 280:
    estimated_cars = 8
elif raw_count >= 150:
    estimated_cars = 7

col1, col2 = st.columns(2)
with col1:
    mode_options = ["自動判定", 9, 8, 7]
    selected_mode = st.radio("車番数モード", mode_options, index=0, horizontal=True)

with col2:
    race_override = st.radio(
        "レース区分判定（B01用）",
        ["自動判定", "対象（予選・一般）", "除外（初特選・準決・決勝）"],
        index=0,
        horizontal=True,
    )

if selected_mode == "自動判定":
    car_count_mode = estimated_cars
else:
    car_count_mode = selected_mode

# 1車あたりに必要なオッズ数（7車:30個, 8車:42個, 9車:56個）
per_car_target = (car_count_mode - 1) * (car_count_mode - 2)
target_total_count = per_car_target * car_count_mode

if len(all_odds_raw) >= target_total_count:
    all_odds_clean = all_odds_raw[-target_total_count:]
else:
    all_odds_clean = all_odds_raw
    st.warning(f"⚠️ オッズデータが不足しています。（検出: {len(all_odds_clean)}件 / 必要: {target_total_count}件）")

# --- 車番ごとの割り振り（1着・2着・3着の正確な組み合わせ付き） ---
cars = list(range(1, car_count_mode + 1))
records = []

for car_idx, car_num in enumerate(cars):
    start_idx = car_idx * per_car_target
    end_idx = start_idx + per_car_target
    car_odds_slice = all_odds_clean[start_idx:end_idx]
    combs = get_keirin_jp_trifecta_order(car_num, car_count_mode)

    for idx, odds_str in enumerate(car_odds_slice):
        if idx >= len(combs):
            break
        try:
            val = float(odds_str)
            if 0 < val < 9998:
                c1, c2, c3 = combs[idx]
                records.append({"first": c1, "second": c2, "third": c3, "odds": val})
        except ValueError:
            pass

if not records:
    st.error("❌ オッズデータを検出できませんでした。テキスト内容をご確認ください。")
    st.stop()

# --- 擬似単勝オッズ計算 ---
pseudo_odds_map = {}

for car in cars:
    car_records = [r for r in records if r["first"] == car]
    valid_odds = [r["odds"] for r in car_records]
    if valid_odds:
        inv_sum = sum(1.0 / odds for odds in valid_odds)
        if inv_sum > 0:
            pseudo_odds_map[car] = round(1.0 / inv_sum, 1)

if not pseudo_odds_map:
    st.warning("計算できるデータがありませんでした。")
    st.stop()

# --- 人気順位・支持率の計算（同率対応） ---
sorted_cars = sorted(pseudo_odds_map.items(), key=lambda x: x[1])

odds_freq = {}
for _, odds in sorted_cars:
    odds_freq[odds] = odds_freq.get(odds, 0) + 1

rank_map = {}
display_rank_map = {}
rank_to_cars = {}

for i, (car, odds) in enumerate(sorted_cars):
    if i > 0 and odds == sorted_cars[i - 1][1]:
        rank_map[car] = rank_map[sorted_cars[i - 1][0]]
    else:
        rank_map[car] = i + 1

    actual_rank = rank_map[car]
    if actual_rank not in rank_to_cars:
        rank_to_cars[actual_rank] = []
    rank_to_cars[actual_rank].append(car)

    if odds_freq[odds] > 1:
        display_rank_map[car] = f"{actual_rank}位（同率）"
    else:
        display_rank_map[car] = f"{actual_rank}位"

inv_totals = {car: 1.0 / odds for car, odds in pseudo_odds_map.items()}
total_inv = sum(inv_totals.values())
support_rates = {car: (inv / total_inv) * 100 for car, inv in inv_totals.items()}

st.markdown("---")

# =====================================================================
# 1. 7車立て版「B01」判定 ＆ 買い目（擬似単勝オッズ表より上に配置）
# =====================================================================
st.markdown("### 🧪 7車立て版「B01」判定 ＆ 買い目")

# 条件1: 7車立て判定
cond_7car = car_count_mode == B01_7CAR_CONFIG["target_cars"]

# 条件2: 除外レース判定
auto_excluded, detected_race_line, auto_grade_msg = detect_race_grade_exclusion(normalized_text)
if race_override == "自動判定":
    is_excluded_race = auto_excluded
    grade_detail = auto_grade_msg
elif race_override == "除外（初特選・準決・決勝）":
    is_excluded_race = True
    grade_detail = "手動設定：除外レース"
else:
    is_excluded_race = False
    grade_detail = "手動設定：対象レース"

cond_race = not is_excluded_race

# 条件3: 軸条件（1 or 5 or 7番車が単独1位）
rank1_cars = rank_to_cars.get(1, [])
is_solo_rank1 = len(rank1_cars) == 1
rank1_car = rank1_cars[0] if is_solo_rank1 else None
cond_axis = is_solo_rank1 and (rank1_car in B01_7CAR_CONFIG["valid_axis_cars"])

# 条件4: 1人気オッズ帯（1.1 〜 1.3倍）
rank1_odds = round(pseudo_odds_map[rank1_car], 1) if is_solo_rank1 else None
cond_odds_band = (
    is_solo_rank1
    and (B01_7CAR_CONFIG["min_rank1_odds"] <= rank1_odds <= B01_7CAR_CONFIG["max_rank1_odds"])
)

# 条件5: 軸（1 or 5 or 7番車）固定の3連単 10.0倍以下の買い目抽出
target_axis_for_bets = rank1_car if cond_axis else None
b01_bets = []
if target_axis_for_bets is not None:
    b01_bets = sorted(
        [
            (r["first"], r["second"], r["third"], r["odds"])
            for r in records
            if r["first"] == target_axis_for_bets and r["odds"] <= B01_7CAR_CONFIG["max_trifecta_odds"]
        ],
        key=lambda x: x[3],
    )

cond_has_bets = len(b01_bets) > 0

is_b01_match = cond_7car and cond_race and cond_axis and cond_odds_band and cond_has_bets

# 総合判定バナー
if is_b01_match:
    st.success(
        f"✅ **【合致】7車立て版「B01」対象レース（軸：{rank1_car}番車 / 擬似単勝 {rank1_odds:.1f}倍 / 計{len(b01_bets)}点）**"
    )
else:
    st.error("⬜ **【非合致】7車立て版「B01」の条件を満たしていません**")

# 判定チェック内訳テーブル
check_rows = [
    {
        "判定": "✅" if cond_7car else "❌",
        "項目": "1. 車番数（7車立て）",
        "現状値": f"{car_count_mode}車立て",
        "基準": "7車立て限定",
    },
    {
        "判定": "✅" if cond_race else "❌",
        "項目": "2. レース区分",
        "現状値": f"{detected_race_line}（{grade_detail}）" if detected_race_line != "レース名未検出" else grade_detail,
        "基準": "初特選・準決勝・決勝を除外",
    },
    {
        "判定": "✅" if cond_axis else "❌",
        "項目": "3. 軸車番（単独1位）",
        "現状値": f"{rank1_car}番車（単独1位）" if is_solo_rank1 else f"同率1位（{', '.join(map(str, rank1_cars))}番車）",
        "基準": "1番車・5番車・7番車のいずれかが単独1位",
    },
    {
        "判定": "✅" if cond_odds_band else "❌",
        "項目": "4. 1人気オッズ帯",
        "現状値": f"{rank1_odds:.1f}倍" if rank1_odds is not None else "---",
        "基準": "1.1 〜 1.3倍",
    },
    {
        "判定": "✅" if cond_has_bets else "❌",
        "項目": "5. 買い目（3連単10.0倍以下）",
        "現状値": f"{len(b01_bets)}点" if cond_axis else "軸条件未達のため対象外",
        "基準": "軸固定 10.0倍以下が1点以上",
    },
]
st.table(pd.DataFrame(check_rows))

# 買い目表示（B01合致時はフォーメーション＆個別買い目を表示）
if is_b01_match:
    st.markdown(f"#### 🎯 B01 買い目（{rank1_car}番車1着固定・10.0倍以下 / 計{len(b01_bets)}点）")

    formations = build_formations(rank1_car, b01_bets)
    st.markdown("**📌 フォーメーションまとめ**")
    st.table(pd.DataFrame(formations))

    with st.expander(f"個別買い目・オッズ一覧を見る（全{len(b01_bets)}点）", expanded=True):
        bet_rows = [
            {
                "買い目": f"{c1}-{c2}-{c3}",
                "3連単オッズ": f"{odds:.1f}倍",
            }
            for c1, c2, c3, odds in b01_bets
        ]
        st.dataframe(pd.DataFrame(bet_rows), use_container_width=True, hide_index=True)

elif cond_7car and is_solo_rank1:
    # 非合致でも、参考として現在1位車番固定の10.0倍以下を確認できるようにする
    ref_bets = sorted(
        [
            (r["first"], r["second"], r["third"], r["odds"])
            for r in records
            if r["first"] == rank1_car and r["odds"] <= B01_7CAR_CONFIG["max_trifecta_odds"]
        ],
        key=lambda x: x[3],
    )
    if ref_bets:
        with st.expander(f"（参考）現在の1位・{rank1_car}番車1着固定の10.0倍以下（計{len(ref_bets)}点）"):
            ref_formations = build_formations(rank1_car, ref_bets)
            st.table(pd.DataFrame(ref_formations))
            ref_rows = [{"買い目": f"{c1}-{c2}-{c3}", "3連単オッズ": f"{odds:.1f}倍"} for c1, c2, c3, odds in ref_bets]
            st.dataframe(pd.DataFrame(ref_rows), use_container_width=True, hide_index=True)

st.markdown("---")

# =====================================================================
# 2. 全車番の擬似単勝オッズ一覧（判定表示の下に配置）
# =====================================================================
st.markdown("### 📋 擬似単勝オッズ一覧")
full_data = []
for car, rank in sorted(rank_map.items(), key=lambda x: (x[1], pseudo_odds_map[x[0]])):
    full_data.append({
        "順位": display_rank_map[car],
        "車番": f"{car}番車",
        "擬似単勝オッズ": f"{pseudo_odds_map[car]:.1f}倍",
        "支持率目安": f"{support_rates[car]:.1f}%",
    })

st.dataframe(pd.DataFrame(full_data), use_container_width=True, hide_index=True)

# =====================================================================
# 3. 8・9車立てモード時のワイド買い目構成（参考表示）
# =====================================================================
if car_count_mode in (8, 9):
    st.markdown("---")
    if car_count_mode == 9:
        target_ranks = [1, 3, 4, 5]
        exclude_pair = {3, 5}
        st.markdown("### 🎯 9車立て ワイド買い目構成（1, 3, 4, 5番人気 / 5点買い）")
    else:
        target_ranks = [1, 2, 3, 4]
        exclude_pair = {2, 4}
        st.markdown("### 🎯 8車立て ワイド買い目構成（1, 2, 3, 4番人気 / 5点買い）")

    target_cars_map = {r: rank_to_cars.get(r, [None])[0] for r in target_ranks}
    if None not in target_cars_map.values():
        all_pairs = list(itertools.combinations(target_ranks, 2))
        purchase_bets = []
        for r1, r2 in all_pairs:
            if set([r1, r2]) == exclude_pair:
                continue
            c1 = target_cars_map[r1]
            c2 = target_cars_map[r2]
            pair_cars = tuple(sorted([c1, c2]))
            purchase_bets.append({
                "組み合わせ": f"{r1}番人気 ＆ {r2}番人気",
                "車番ペア": f"{pair_cars[0]}番車 － {pair_cars[1]}番車",
            })
        st.table(pd.DataFrame(purchase_bets))
