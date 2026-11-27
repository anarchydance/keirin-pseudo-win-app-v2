import streamlit as st
import re
import pandas as pd
import itertools

st.set_page_config(page_title="競輪 擬似単勝オッズ計算アプリ", layout="centered")

st.title("競輪 擬似単勝オッズ計算アプリ")
st.caption("三連単オッズテキストから、擬似単勝オッズ・買い目・戦略B（7車立て仮）合致判定を表示します。")

st.markdown("---")

# --- 戦略B（7車立て・仮バージョン）判定パラメータ ---
# 必要に応じて実戦検証の条件に合わせて調整してください
STRATEGY_B_7CAR_CONFIG = {
    "target_cars": 7,
    "max_rank1_odds": 2.5,      # 1番人気の擬似単勝オッズ上限（仮）
    "min_rank1_rank2_gap": 1.5, # 1番人気と2番人気の擬似単勝オッズ差の下限（仮）
    "target_ranks": [1, 2, 3, 4],
    "exclude_pair": {2, 4},
}


def evaluate_strategy_b_7car(car_count: int, sorted_cars: list, pseudo_odds_map: dict):
    """戦略B（7車立て・仮バージョン）の合致判定を行う"""
    if car_count != STRATEGY_B_7CAR_CONFIG["target_cars"]:
        return False, [f"7車立てではありません（現在: {car_count}車立て）"]

    if len(sorted_cars) < 2:
        return False, ["比較可能な車番データが不足しています"]

    reasons = []
    is_match = True

    rank1_car, rank1_odds = sorted_cars[0]
    _, rank2_odds = sorted_cars[1]
    odds_gap = round(rank2_odds - rank1_odds, 1)

    if rank1_odds > STRATEGY_B_7CAR_CONFIG["max_rank1_odds"]:
        is_match = False
        reasons.append(
            f"1番人気（{rank1_car}番車）の擬似単勝 {rank1_odds:.1f}倍 が基準（{STRATEGY_B_7CAR_CONFIG['max_rank1_odds']:.1f}倍以下）を超過"
        )
    else:
        reasons.append(
            f"1番人気（{rank1_car}番車）の擬似単勝 {rank1_odds:.1f}倍 は基準内"
        )

    if odds_gap < STRATEGY_B_7CAR_CONFIG["min_rank1_rank2_gap"]:
        is_match = False
        reasons.append(
            f"1〜2番人気オッズ差 {odds_gap:.1f}倍 が基準（{STRATEGY_B_7CAR_CONFIG['min_rank1_rank2_gap']:.1f}倍以上）未満"
        )
    else:
        reasons.append(
            f"1〜2番人気オッズ差 {odds_gap:.1f}倍 は基準内"
        )

    return is_match, reasons


# --- URLパラメーターの取得（ブックマークレット連携用） ---
query_params = st.query_params
default_text = query_params.get("odds_text", "")

st.subheader("📊 オッズテキスト")
pasted_text = st.text_area(
    "オッズテキスト（ブックマークレットから自動入力されます）",
    value=default_text,
    height=160,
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

col1, col2 = st.columns([2, 1])
with col1:
    mode_options = ["自動判定", 9, 8, 7]
    selected_mode = st.radio("車番数モード", mode_options, index=0, horizontal=True)

if selected_mode == "自動判定":
    car_count_mode = estimated_cars
    st.info(f"💡 検出オッズ数（{raw_count}件）から **{car_count_mode}車立て** として判定しました。")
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

# --- 車番ごとの割り振り ---
cars = list(range(1, car_count_mode + 1))
records = []

for car_idx, car_num in enumerate(cars):
    start_idx = car_idx * per_car_target
    end_idx = start_idx + per_car_target
    car_odds_slice = all_odds_clean[start_idx:end_idx]

    for odds_str in car_odds_slice:
        try:
            val = float(odds_str)
            if 0 < val < 9998:
                records.append({"first": car_num, "odds": val})
        except ValueError:
            pass

if not records:
    st.error("❌ オッズデータを検出できませんでした。テキスト内容をご確認ください。")
    st.stop()

st.success(f"データ解析成功！ （有効データ総数: {len(records)} 組 / 設定: {car_count_mode}車立て）")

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

# --- 1. 擬似単勝オッズ一覧 ---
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

st.markdown("---")

# --- 2. 戦略B（7車立て・仮バージョン）合致判定 ---
st.markdown("### 🧪 戦略B（7車立て・仮バージョン）合致判定")
is_b_match, match_reasons = evaluate_strategy_b_7car(car_count_mode, sorted_cars, pseudo_odds_map)

if is_b_match:
    st.success("✅ **合致：戦略B（7車立て・仮バージョン）の条件を満たしています**")
else:
    st.warning("⬜ **非合致：戦略B（7車立て・仮バージョン）の条件を満たしていません**")

for reason in match_reasons:
    st.write(f"- {reason}")

st.markdown("---")

# --- 3. 買い目 ---
if car_count_mode == 9:
    target_ranks = [1, 3, 4, 5]
    exclude_pair = {3, 5}
    st.markdown("### 🎯 買い目（9車立て / 1, 3, 4, 5番人気・5点）")
else:
    target_ranks = [1, 2, 3, 4]
    exclude_pair = {2, 4}
    st.markdown(f"### 🎯 買い目（{car_count_mode}車立て / 1, 2, 3, 4番人気・5点）")

target_cars_map = {r: rank_to_cars.get(r, [None])[0] for r in target_ranks}

if None in target_cars_map.values():
    st.warning("指定された人気順位に対応する車番を特定できませんでした。")
else:
    all_pairs = list(itertools.combinations(target_ranks, 2))
    purchase_bets = []
    excluded_bets = []

    for r1, r2 in all_pairs:
        c1 = target_cars_map[r1]
        c2 = target_cars_map[r2]
        pair_cars = tuple(sorted([c1, c2]))

        bet_info = {
            "組み合わせ": f"{r1}番人気 ＆ {r2}番人気",
            "車番ペア": f"{pair_cars[0]}番車 － {pair_cars[1]}番車",
        }

        if set([r1, r2]) == exclude_pair:
            excluded_bets.append(bet_info)
        else:
            purchase_bets.append(bet_info)

    st.markdown("#### ✅ 購入する買い目（計5点）")
    if purchase_bets:
        st.table(pd.DataFrame(purchase_bets))
    else:
        st.info("購入対象の買い目がありません。")

    if excluded_bets:
        st.markdown("#### 🚫 除外する買い目")
        st.table(pd.DataFrame(excluded_bets))
