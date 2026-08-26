"""Historical market blind-test replay engine."""
from __future__ import annotations

import random
import uuid
from typing import Dict, List, Optional, Tuple
from ashare_agent.datafeeds.provider import LocalSqliteStore, MarketDataProvider
from ashare_agent.replay.indicators import IndicatorCalculator
from ashare_agent.schemas.models import BarData, MaskedBarData, PRODUCTION_SOURCES


class ReplayEpisode:
    """Represents a single blind-test replay session."""

    def __init__(
        self,
        episode_id: str,
        symbol: str,
        symbol_name: str,
        full_bars: List[BarData],
        warmup_len: int = 120,
        max_steps: int = 60,
        seed: Optional[int] = None,
    ):
        self.episode_id = episode_id
        self.symbol = symbol
        self.symbol_name = symbol_name
        self.full_bars = full_bars
        self.warmup_len = warmup_len
        self.max_steps = max_steps
        self.seed = seed

        # Current pointer in full_bars: starts at warmup_len - 1
        self.cursor_idx = warmup_len - 1
        self.step_index = 0
        self.is_finished = False

        # Precalculate warmup masked bars
        self.visible_masked_bars: List[MaskedBarData] = []
        for i in range(self.warmup_len):
            m_bar = IndicatorCalculator.calculate_masked_bar(self.full_bars, i, i - (self.warmup_len - 1))
            self.visible_masked_bars.append(m_bar)

    def current_visible_bars(self) -> List[MaskedBarData]:
        return self.visible_masked_bars

    def current_raw_bar(self) -> BarData:
        return self.full_bars[self.cursor_idx]

    def peek_next_raw_bar(self) -> Optional[BarData]:
        if self.cursor_idx + 1 < len(self.full_bars):
            return self.full_bars[self.cursor_idx + 1]
        return None

    def step(self) -> Tuple[Optional[MaskedBarData], bool]:
        """Advance cursor by 1 bar."""
        if self.is_finished:
            return None, True

        if self.cursor_idx + 1 >= len(self.full_bars) or self.step_index >= self.max_steps:
            self.is_finished = True
            return None, True

        self.cursor_idx += 1
        self.step_index += 1

        m_bar = IndicatorCalculator.calculate_masked_bar(self.full_bars, self.cursor_idx, self.step_index)
        self.visible_masked_bars.append(m_bar)

        if self.cursor_idx + 1 >= len(self.full_bars) or self.step_index >= self.max_steps:
            self.is_finished = True

        return m_bar, self.is_finished

    def reveal(self) -> Dict[str, str]:
        """Reveal real metadata after episode is finished."""
        return {
            "symbol": self.symbol,
            "symbol_name": self.symbol_name,
            "start_date": self.full_bars[self.warmup_len - 1].dt,
            "current_date": self.full_bars[self.cursor_idx].dt,
            "end_date": self.full_bars[-1].dt,
            "total_steps": str(self.step_index),
        }


class ReplayEngine:
    """Manages replay episodes, sampling, dataset splits and blind-testing."""

    def __init__(self, store: LocalSqliteStore, data_provider: MarketDataProvider):
        self.store = store
        self.data_provider = data_provider
        self.active_episodes: Dict[str, ReplayEpisode] = {}

    def create_episode(
        self,
        symbol: Optional[str] = None,
        start_date: Optional[str] = None,
        warmup_len: int = 120,
        max_steps: int = 60,
        seed: Optional[int] = None,
        dataset_split: str = "train",  # train, val, test
    ) -> ReplayEpisode:
        if seed is not None:
            random.seed(seed)

        saved_symbols = self.store.list_saved_symbols(sources=PRODUCTION_SOURCES)
        if not saved_symbols:
            raise RuntimeError("No historical market data available in store. 请先下载正式行情数据。")

        target_symbol = symbol or random.choice(saved_symbols)
        instruments = {i["symbol"]: i["name"] for i in self.store.get_instruments()}
        symbol_name = instruments.get(target_symbol, target_symbol)

        all_bars = self.store.load_bars(target_symbol, sources=PRODUCTION_SOURCES)
        if len(all_bars) < warmup_len + 30:
            raise ValueError(f"Insufficient bars for {target_symbol}: {len(all_bars)} < {warmup_len + 30}")

        # Split dataset by time to avoid leakage across train/val/test
        n = len(all_bars)
        train_end = int(n * 0.70)
        val_end = int(n * 0.85)

        if dataset_split == "train":
            split_bars = all_bars[:train_end]
        elif dataset_split == "val":
            split_bars = all_bars[train_end:val_end]
        elif dataset_split == "test":
            split_bars = all_bars[val_end:]
        else:
            split_bars = all_bars

        if len(split_bars) < warmup_len + 20:
            split_bars = all_bars  # fallback if split window is too small

        # Choose start index
        max_start_idx = len(split_bars) - warmup_len - 20
        if max_start_idx > 0:
            chosen_start = random.randint(0, max_start_idx)
        else:
            chosen_start = 0

        episode_bars = split_bars[chosen_start : chosen_start + warmup_len + max_steps + 5]

        episode_id = f"ep_{uuid.uuid4().hex[:10]}"
        episode = ReplayEpisode(
            episode_id=episode_id,
            symbol=target_symbol,
            symbol_name=symbol_name,
            full_bars=episode_bars,
            warmup_len=warmup_len,
            max_steps=max_steps,
            seed=seed,
        )
        self.active_episodes[episode_id] = episode
        return episode

    def get_episode(self, episode_id: str) -> Optional[ReplayEpisode]:
        return self.active_episodes.get(episode_id)
