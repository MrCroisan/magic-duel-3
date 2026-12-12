import random
from typing import Dict, List, Optional, Tuple

MAX_HP = 100
MAX_MP = 10
HAND_SIZE = 3
SKIP_MP_GAIN = 3
CRIT_CHANCE = 0.10
CRIT_MULTIPLIER = 1.5
WIN_RATING_GAIN = 25
LOSS_RATING_PENALTY = 15
TURN_TIMEOUT_SECONDS = 30


def deal_initial_hand(all_spell_ids: List[int]) -> List[int]:
    if len(all_spell_ids) < HAND_SIZE:
        raise ValueError("В базе недостаточно заклинаний для формирования руки")
    return random.sample(all_spell_ids, HAND_SIZE)


def replace_card_in_hand(
    current_hand: List[int], used_spell_id: int, all_spell_ids: List[int]
) -> List[int]:
    new_hand = list(current_hand)
    idx = new_hand.index(used_spell_id)
    remaining = [sid for sid in new_hand if sid != used_spell_id]
    candidates = [
        sid for sid in all_spell_ids if sid not in remaining and sid != used_spell_id
    ]
    if not candidates:
        candidates = [sid for sid in all_spell_ids if sid not in remaining]
    replacement = random.choice(candidates)
    new_hand[idx] = replacement
    return new_hand


def calculate_spell_effect(
    spell_name: str,
    spell_type: str,
    value: int,
    secondary_value: int,
    mana_cost: int,
    icon_code: str,
    caster_name: str,
    caster_hp: int,
    caster_mp: int,
    target_hp: int,
    crit_roll: Optional[float] = None,
) -> Dict:
    if caster_mp < mana_cost:
        raise ValueError("Недостаточно маны для этого заклинания")

    caster_mp_after = caster_mp - mana_cost
    caster_hp_after = caster_hp
    target_hp_after = target_hp
    damage_dealt = 0
    heal_done = 0
    mana_restored = 0
    is_crit = False
    animation = "damage"

    if spell_type == "damage":
        roll = random.random() if crit_roll is None else crit_roll
        is_crit = roll < CRIT_CHANCE
        damage_dealt = int(round(value * CRIT_MULTIPLIER)) if is_crit else value
        target_hp_after = max(0, target_hp - damage_dealt)
        animation = "crit" if is_crit else "damage"

        if secondary_value > 0:
            healed_target = min(MAX_HP, caster_hp + secondary_value)
            heal_done = healed_target - caster_hp
            caster_hp_after = healed_target

        crit_label = " [КРИТ!]" if is_crit else ""
        if heal_done > 0:
            log_text = (
                f"{caster_name}: {spell_name} > {damage_dealt} урона{crit_label}, "
                f"+{heal_done} HP"
            )
        else:
            log_text = f"{caster_name}: {spell_name} > {damage_dealt} урона{crit_label}"

    elif spell_type == "heal":
        healed_target = min(MAX_HP, caster_hp + value)
        heal_done = healed_target - caster_hp
        caster_hp_after = healed_target
        animation = "heal"
        log_text = f"{caster_name}: {spell_name} > +{heal_done} HP"

    elif spell_type == "mana":
        restored_target = min(MAX_MP, caster_mp_after + value)
        mana_restored = restored_target - caster_mp_after
        caster_mp_after = restored_target
        animation = "mana"
        log_text = f"{caster_name}: {spell_name} > +{mana_restored} MP"

    else:
        raise ValueError(f"Неизвестный тип заклинания: {spell_type}")

    return {
        "caster_hp_after": caster_hp_after,
        "caster_mp_after": caster_mp_after,
        "target_hp_after": target_hp_after,
        "damage_dealt": damage_dealt,
        "heal_done": heal_done,
        "mana_restored": mana_restored,
        "is_crit": is_crit,
        "animation": animation,
        "log_text": log_text,
        "icon_code": icon_code,
    }


def calculate_skip_turn(
    caster_name: str, caster_mp: int, is_timeout: bool = False
) -> Dict:
    mp_after = min(MAX_MP, caster_mp + SKIP_MP_GAIN)
    mana_restored = mp_after - caster_mp
    reason = "Тайм-аут хода" if is_timeout else "Пропуск хода"
    log_text = f"{caster_name}: {reason} > +{mana_restored} MP"
    return {
        "caster_mp_after": mp_after,
        "mana_restored": mana_restored,
        "animation": "mana",
        "log_text": log_text,
    }


def calculate_rating_changes(
    winner_rating: int, loser_rating: int
) -> Tuple[int, int, int, int]:
    winner_new = winner_rating + WIN_RATING_GAIN
    loser_new = max(0, loser_rating - LOSS_RATING_PENALTY)
    return (
        winner_new,
        winner_new - winner_rating,
        loser_new,
        loser_new - loser_rating,
    )


def choose_bot_spell(
    hand_spells: List[Dict], bot_hp: int, bot_mp: int, player_hp: int
) -> Optional[Dict]:
    playable = [s for s in hand_spells if s["mana_cost"] <= bot_mp]
    if not playable:
        return None

    # 1. Добиваем игрока, если хватает урона
    damage_spells = [s for s in playable if s["type"] == "damage"]
    for sp in sorted(damage_spells, key=lambda x: x["value"], reverse=True):
        if sp["value"] >= player_hp:
            return sp

    # 2. Лечимся при низком здоровье
    if bot_hp <= 45:
        heals = [s for s in playable if s["type"] == "heal"]
        if heals and bot_hp <= 38:
            return heals[0]
        vamp = [s for s in playable if s.get("secondary_value", 0) > 0]
        if vamp:
            return vamp[0]
        if heals:
            return heals[0]

    # 3. Медитация, если мало маны и она доступна
    if bot_mp <= 3:
        mana_spells = [s for s in playable if s["type"] == "mana"]
        if mana_spells and random.random() < 0.75:
            return mana_spells[0]

    # 4. Иначе атакуем, отдавая предпочтение более сильному заклинанию
    if damage_spells:
        sorted_dmg = sorted(damage_spells, key=lambda x: x["value"], reverse=True)
        if len(sorted_dmg) > 1 and random.random() < 0.25:
            return sorted_dmg[1]
        return sorted_dmg[0]

    # 5. Если нет атакующих карт и HP не полный — лечимся или копим ману
    if bot_hp < MAX_HP:
        heals = [s for s in playable if s["type"] == "heal"]
        if heals:
            return heals[0]

    mana_spells = [s for s in playable if s["type"] == "mana"]
    if mana_spells and bot_mp < MAX_MP:
        return mana_spells[0]

    return None