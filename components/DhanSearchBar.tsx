import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  Command,
  Plus,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";

export type AssetCategory =
  | "All"
  | "Stocks"
  | "F&O"
  | "ETFs"
  | "Mutual Funds"
  | "Indices";

export interface SearchInstrument {
  symbol: string;
  ticker: string;
  name: string;
  exchange: "NSE" | "BSE" | string;
  category: Exclude<AssetCategory, "All">;
  sector?: string;
  price?: number | null;
  changePct?: number | null;
  brands?: string[];
  brandMatch?: string | null;
  score?: number;
}

export interface DhanSearchBarProps {
  /** Optional external dataset; falls back to built-in multi-asset + brand catalog. */
  instruments?: SearchInstrument[];
  /** Optional async remote/backend search handler (e.g. GET /api/search). */
  onSearch?: (query: string, category: AssetCategory) => Promise<SearchInstrument[]>;
  /** Called when user presses Enter or clicks a result row. */
  onSelect: (instrument: SearchInstrument) => void;
  /** Controlled or initial watchlist symbols (e.g. ["TCS.NS", "NESTLEIND.NS"]). */
  watchlistSymbols?: string[];
  /** Called when user clicks the quick "+ Watchlist" icon button on a row. */
  onToggleWatchlist?: (instrument: SearchInstrument) => void;
  /** Debounce delay in ms for async search requests. */
  debounceMs?: number;
  /** Placeholder text inside the search input. */
  placeholder?: string;
  /** Optional className for outer wrapper. */
  className?: string;
}

export const ASSET_CATEGORIES: AssetCategory[] = [
  "All",
  "Stocks",
  "F&O",
  "ETFs",
  "Mutual Funds",
  "Indices",
];

/** Default Indian multi-asset dataset with consumer brand-to-ticker mappings. */
export const DEFAULT_INSTRUMENTS: SearchInstrument[] = [
  {
    symbol: "NESTLEIND.NS",
    ticker: "NESTLEIND",
    name: "Nestle India Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "FMCG",
    price: 2248.3,
    changePct: 1.09,
    brands: ["Maggi", "Nescafe", "KitKat", "Munch", "Milkybar", "Cerelac"],
  },
  {
    symbol: "RELIANCE.NS",
    ticker: "RELIANCE",
    name: "Reliance Industries Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Energy",
    price: 1284.5,
    changePct: 1.18,
    brands: ["Jio", "JioMart", "Reliance Trends", "Hamleys", "RIL"],
  },
  {
    symbol: "TCS.NS",
    ticker: "TCS",
    name: "Tata Consultancy Services Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "IT",
    price: 2572.5,
    changePct: 0.84,
    brands: ["TCS iON", "Tata Consultancy"],
  },
  {
    symbol: "HDFCBANK.NS",
    ticker: "HDFCBANK",
    name: "HDFC Bank Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Banking",
    price: 1742.8,
    changePct: 0.62,
    brands: ["PayZapp", "Millennia"],
  },
  {
    symbol: "TITAN.NS",
    ticker: "TITAN",
    name: "Titan Company Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Consumer",
    price: 3312.75,
    changePct: 1.64,
    brands: ["Tanishq", "Fastrack", "Sonata", "CaratLane", "Mia"],
  },
  {
    symbol: "HINDUNILVR.NS",
    ticker: "HINDUNILVR",
    name: "Hindustan Unilever Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "FMCG",
    price: 2465.0,
    changePct: -0.28,
    brands: ["Dove", "Surf Excel", "Lifebuoy", "Lakme", "Kissan", "Knorr", "Lux"],
  },
  {
    symbol: "ITC.NS",
    ticker: "ITC",
    name: "ITC Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "FMCG",
    price: 476.9,
    changePct: 0.42,
    brands: ["Aashirvaad", "Sunfeast", "YiPPee", "Classmate", "Bingo", "Fiama"],
  },
  {
    symbol: "EICHERMOT.NS",
    ticker: "EICHERMOT",
    name: "Eicher Motors Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Automobile",
    price: 4892.2,
    changePct: 1.92,
    brands: ["Royal Enfield", "Bullet", "Classic 350", "Himalayan"],
  },
  {
    symbol: "TRENT.NS",
    ticker: "TRENT",
    name: "Trent Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Retail",
    price: 6480.0,
    changePct: 2.34,
    brands: ["Zudio", "Westside", "Star Bazaar"],
  },
  {
    symbol: "PIDILITIND.NS",
    ticker: "PIDILITIND",
    name: "Pidilite Industries Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Chemicals",
    price: 3085.1,
    changePct: 0.37,
    brands: ["Fevicol", "Fevikwik", "Dr. Fixit", "M-Seal"],
  },
  {
    symbol: "ETERNAL.NS",
    ticker: "ETERNAL",
    name: "Eternal Limited (Zomato)",
    exchange: "NSE",
    category: "Stocks",
    sector: "Consumer Tech",
    price: 268.4,
    changePct: 2.85,
    brands: ["Zomato", "Blinkit", "District", "Hyperpure"],
  },
  {
    symbol: "TATAMOTORS.NS",
    ticker: "TATAMOTORS",
    name: "Tata Motors Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Automobile",
    price: 818.45,
    changePct: -1.12,
    brands: ["Nexon", "Harrier", "Safari", "Punch", "Jaguar", "Land Rover"],
  },
  {
    symbol: "TATASTEEL.NS",
    ticker: "TATASTEEL",
    name: "Tata Steel Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Metals",
    price: 148.35,
    changePct: -0.74,
    brands: ["Tiscon", "Tata Shaktee"],
  },
  {
    symbol: "TATAPOWER.NS",
    ticker: "TATAPOWER",
    name: "Tata Power Company Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Power",
    price: 428.7,
    changePct: 0.96,
    brands: ["EZ Charge", "Tata Power Solar"],
  },
  {
    symbol: "TATACONSUM.NS",
    ticker: "TATACONSUM",
    name: "Tata Consumer Products Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "FMCG",
    price: 968.9,
    changePct: 0.44,
    brands: ["Tata Tea", "Tata Salt", "Tetley", "Starbucks India", "Sampann"],
  },
  {
    symbol: "TATAELXSI.NS",
    ticker: "TATAELXSI",
    name: "Tata Elxsi Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "IT",
    price: 6740.0,
    changePct: 0.72,
  },
  {
    symbol: "TATACHEM.NS",
    ticker: "TATACHEM",
    name: "Tata Chemicals Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Chemicals",
    price: 1042.3,
    changePct: 0.41,
  },
  {
    symbol: "TATACOMM.NS",
    ticker: "TATACOMM",
    name: "Tata Communications Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Telecom",
    price: 1785.6,
    changePct: 0.95,
  },
  {
    symbol: "TATAINVEST.NS",
    ticker: "TATAINVEST",
    name: "Tata Investment Corporation Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Finance",
    price: 6520.0,
    changePct: 1.32,
  },
  {
    symbol: "TATATECH.NS",
    ticker: "TATATECH",
    name: "Tata Technologies Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "IT",
    price: 924.8,
    changePct: 1.04,
  },
  {
    symbol: "INDHOTEL.NS",
    ticker: "INDHOTEL",
    name: "The Indian Hotels Company Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Hospitality",
    price: 792.4,
    changePct: 1.48,
    brands: ["Taj Hotels", "Ginger Hotels", "Vivanta"],
  },
  {
    symbol: "VOLTAS.NS",
    ticker: "VOLTAS",
    name: "Voltas Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Consumer Durables",
    price: 1742.1,
    changePct: 1.05,
    brands: ["Voltas Beko"],
  },
  {
    symbol: "BHARTIARTL.NS",
    ticker: "BHARTIARTL",
    name: "Bharti Airtel Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "Telecom",
    price: 1624.15,
    changePct: 1.45,
    brands: ["Airtel", "Wynk", "Xstream"],
  },
  {
    symbol: "INFY.NS",
    ticker: "INFY",
    name: "Infosys Limited",
    exchange: "NSE",
    category: "Stocks",
    sector: "IT",
    price: 1889.6,
    changePct: -0.52,
    brands: ["Infosys", "Finacle"],
  },
  {
    symbol: "TCS.BO",
    ticker: "TCS",
    name: "Tata Consultancy Services Limited",
    exchange: "BSE",
    category: "Stocks",
    sector: "IT",
    price: 2571.8,
    changePct: 0.81,
  },
  // F&O
  {
    symbol: "NIFTY-FUT.NFO",
    ticker: "NIFTY FUT",
    name: "NIFTY 50 Current Month Futures",
    exchange: "NSE",
    category: "F&O",
    price: 24235.0,
    changePct: 0.72,
  },
  {
    symbol: "BANKNIFTY-FUT.NFO",
    ticker: "BANKNIFTY FUT",
    name: "BANKNIFTY Current Month Futures",
    exchange: "NSE",
    category: "F&O",
    price: 52280.5,
    changePct: 0.98,
  },
  {
    symbol: "NIFTY-24200CE.NFO",
    ticker: "NIFTY 24200 CE",
    name: "NIFTY Weekly Call Option",
    exchange: "NSE",
    category: "F&O",
    price: 184.25,
    changePct: 18.4,
  },
  // ETFs
  {
    symbol: "NIFTYBEES.NS",
    ticker: "NIFTYBEES",
    name: "Nippon India ETF Nifty 50 BeES",
    exchange: "NSE",
    category: "ETFs",
    price: 268.45,
    changePct: 0.66,
  },
  {
    symbol: "GOLDBEES.NS",
    ticker: "GOLDBEES",
    name: "Nippon India ETF Gold BeES",
    exchange: "NSE",
    category: "ETFs",
    price: 64.18,
    changePct: 0.44,
  },
  {
    symbol: "BANKBEES.NS",
    ticker: "BANKBEES",
    name: "Nippon India ETF Bank BeES",
    exchange: "NSE",
    category: "ETFs",
    price: 532.1,
    changePct: 0.91,
  },
  // Mutual Funds
  {
    symbol: "PPFAS-FLEXI.MF",
    ticker: "PPFAS FLEXI",
    name: "Parag Parikh Flexi Cap Fund Direct Growth",
    exchange: "NSE",
    category: "Mutual Funds",
    price: 86.42,
    changePct: 0.54,
  },
  {
    symbol: "HDFC-MIDCAP.MF",
    ticker: "HDFC MIDCAP",
    name: "HDFC Mid-Cap Opportunities Fund Direct Growth",
    exchange: "NSE",
    category: "Mutual Funds",
    price: 198.35,
    changePct: 0.89,
  },
  // Indices
  {
    symbol: "^NSEI",
    ticker: "NIFTY 50",
    name: "NSE Benchmark 50 Index",
    exchange: "NSE",
    category: "Indices",
    price: 24188.65,
    changePct: 0.68,
  },
  {
    symbol: "^BSESN",
    ticker: "SENSEX",
    name: "BSE 30 Benchmark Index",
    exchange: "BSE",
    category: "Indices",
    price: 79842.1,
    changePct: 0.62,
  },
  {
    symbol: "^NSEBANK",
    ticker: "BANKNIFTY",
    name: "NIFTY Bank Sector Index",
    exchange: "NSE",
    category: "Indices",
    price: 52140.3,
    changePct: 0.94,
  },
];

function normalize(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]/g, "");
}

function isSubsequence(needle: string, haystack: string): boolean {
  if (!needle) return false;
  let i = 0;
  for (let j = 0; j < haystack.length && i < needle.length; j += 1) {
    if (haystack[j] === needle[i]) i += 1;
  }
  return i === needle.length;
}

function scoreLocalInstrument(
  query: string,
  item: SearchInstrument
): { score: number; brandMatch: string | null } {
  const qRaw = query.trim().toLowerCase();
  const qNorm = normalize(query);
  if (!qNorm) return { score: 100, brandMatch: null };

  const tickerNorm = normalize(item.ticker);
  const nameRaw = item.name.toLowerCase();

  // Brand-to-ticker mapping check (e.g. "Maggi" -> NESTLEIND)
  let matchedBrand: string | null = item.brandMatch ?? null;
  if (!matchedBrand && item.brands?.length) {
    for (const brand of item.brands) {
      const bLower = brand.toLowerCase();
      const bNorm = normalize(brand);
      if (
        bLower === qRaw ||
        (qNorm.length >= 3 && bNorm.startsWith(qNorm)) ||
        (qNorm.length >= 4 && bNorm.includes(qNorm))
      ) {
        if (!nameRaw.includes(bLower)) {
          matchedBrand = brand;
          break;
        }
      }
    }
  }

  if (tickerNorm === qNorm) return { score: 100, brandMatch: null };
  if (tickerNorm.startsWith(qNorm)) return { score: 94, brandMatch: matchedBrand };
  if (matchedBrand) return { score: 91, brandMatch: matchedBrand };
  if (nameRaw.includes(qRaw)) return { score: 84, brandMatch: null };
  if (tickerNorm.includes(qNorm)) return { score: 80, brandMatch: null };
  if (qNorm.length >= 3 && isSubsequence(qNorm, tickerNorm)) {
    return { score: 68, brandMatch: null };
  }
  return { score: 0, brandMatch: null };
}

function formatInr(price?: number | null): string {
  if (price === null || price === undefined || Number.isNaN(price)) return "--";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(price);
}

export const DhanSearchBar: React.FC<DhanSearchBarProps> = ({
  instruments = DEFAULT_INSTRUMENTS,
  onSearch,
  onSelect,
  watchlistSymbols = [],
  onToggleWatchlist,
  debounceMs = 130,
  placeholder = "Search stocks, F&O, ETFs, or brands like Maggi, Tanishq…",
  className = "",
}) => {
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [category, setCategory] = useState<AssetCategory>("All");
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [remoteResults, setRemoteResults] = useState<SearchInstrument[] | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [localWatchlist, setLocalWatchlist] = useState<Set<string>>(
    () => new Set(watchlistSymbols)
  );

  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const rowRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const activeWatchlistSet = useMemo(
    () => (onToggleWatchlist ? new Set(watchlistSymbols) : localWatchlist),
    [onToggleWatchlist, watchlistSymbols, localWatchlist]
  );

  // Debounce query updates for remote search without stalling local autocomplete
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query);
    }, debounceMs);
    return () => window.clearTimeout(timer);
  }, [query, debounceMs]);

  // Optional async search callback
  useEffect(() => {
    if (!onSearch || !isOpen) return;
    let cancelled = false;
    setIsLoading(true);
    onSearch(debouncedQuery, category)
      .then((rows) => {
        if (!cancelled) setRemoteResults(rows);
      })
      .catch(() => {
        if (!cancelled) setRemoteResults(null);
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [debouncedQuery, category, isOpen, onSearch]);

  // Global "/" shortcut to focus the search bar from anywhere
  useEffect(() => {
    const onGlobalKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      const isEditing =
        tag === "input" ||
        tag === "textarea" ||
        tag === "select" ||
        Boolean(target?.isContentEditable);

      if (event.key === "/" && !isEditing) {
        event.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
        setIsOpen(true);
      }
    };
    window.addEventListener("keydown", onGlobalKeyDown);
    return () => window.removeEventListener("keydown", onGlobalKeyDown);
  }, []);

  // Close dropdown when clicking outside
  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, []);

  // Compute instant scored results across all categories (for accurate tab counts)
  const allMatched = useMemo(() => {
    const pool = remoteResults && query === debouncedQuery ? remoteResults : instruments;
    return pool
      .map((item) => {
        const { score, brandMatch } = scoreLocalInstrument(query, item);
        return { ...item, score, brandMatch: item.brandMatch ?? brandMatch };
      })
      .filter((item) => item.score > 0)
      .sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
  }, [instruments, remoteResults, query, debouncedQuery]);

  const categoryCounts = useMemo(() => {
    const counts: Record<AssetCategory, number> = {
      All: allMatched.length,
      Stocks: 0,
      "F&O": 0,
      ETFs: 0,
      "Mutual Funds": 0,
      Indices: 0,
    };
    for (const item of allMatched) {
      if (item.category in counts) {
        counts[item.category] += 1;
      }
    }
    return counts;
  }, [allMatched]);

  const visibleResults = useMemo(() => {
    const filtered =
      category === "All"
        ? allMatched
        : allMatched.filter((item) => item.category === category);
    return filtered.slice(0, 15);
  }, [allMatched, category]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query, category]);

  useEffect(() => {
    const el = rowRefs.current[activeIndex];
    if (el && isOpen) {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, isOpen]);

  const handleSelect = useCallback(
    (item: SearchInstrument) => {
      setQuery(item.ticker);
      setIsOpen(false);
      onSelect(item);
    },
    [onSelect]
  );

  const handleWatchlistClick = useCallback(
    (event: React.MouseEvent, item: SearchInstrument) => {
      event.preventDefault();
      event.stopPropagation();
      if (onToggleWatchlist) {
        onToggleWatchlist(item);
      } else {
        setLocalWatchlist((prev) => {
          const next = new Set(prev);
          if (next.has(item.symbol)) next.delete(item.symbol);
          else next.add(item.symbol);
          return next;
        });
      }
    },
    [onToggleWatchlist]
  );

  const handleInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (!isOpen && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      setIsOpen(true);
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (visibleResults.length > 0) {
        setActiveIndex((prev) => (prev + 1) % visibleResults.length);
      }
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (visibleResults.length > 0) {
        setActiveIndex((prev) => (prev - 1 + visibleResults.length) % visibleResults.length);
      }
    } else if (event.key === "Enter") {
      if (isOpen && visibleResults[activeIndex]) {
        event.preventDefault();
        handleSelect(visibleResults[activeIndex]);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      setIsOpen(false);
      inputRef.current?.blur();
    }
  };

  return (
    <div ref={containerRef} className={`relative w-full max-w-2xl ${className}`}>
      {/* Search Input Bar (fixed height for zero layout shift) */}
      <div
        className={[
          "flex h-11 items-center gap-2.5 rounded-xl border px-3 transition-colors",
          "bg-white text-gray-900 border-gray-200 shadow-sm",
          "dark:bg-[#16181F] dark:text-[#F3F4F6] dark:border-white/10",
          isOpen
            ? "ring-2 ring-[#6C3CE9]/35 border-[#6C3CE9] dark:border-[#6C3CE9]"
            : "hover:border-gray-300 dark:hover:border-white/20",
        ].join(" ")}
      >
        <Search className="h-4 w-4 shrink-0 text-gray-400 dark:text-[#9CA3AF]" />

        <input
          ref={inputRef}
          type="text"
          value={query}
          role="combobox"
          aria-expanded={isOpen}
          aria-controls="dhan-search-listbox"
          aria-autocomplete="list"
          aria-activedescendant={
            isOpen && visibleResults[activeIndex]
              ? `dhan-search-opt-${activeIndex}`
              : undefined
          }
          placeholder={placeholder}
          onFocus={() => setIsOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            if (!isOpen) setIsOpen(true);
          }}
          onKeyDown={handleInputKeyDown}
          className="h-full w-full min-w-0 bg-transparent text-sm font-medium outline-none placeholder:text-gray-400 dark:placeholder:text-[#6B7280]"
        />

        {/* Fixed-width right status slot to avoid horizontal layout jitter */}
        <div className="flex shrink-0 items-center gap-1.5">
          {query ? (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                inputRef.current?.focus();
              }}
              aria-label="Clear search"
              className="flex h-6 w-6 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700 dark:hover:bg-white/10 dark:hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : (
            <kbd className="hidden sm:inline-flex h-6 items-center gap-0.5 rounded-md border border-gray-200 bg-gray-50 px-1.5 font-mono text-[11px] font-semibold text-gray-500 dark:border-white/10 dark:bg-[#0D0E12] dark:text-[#9CA3AF]">
              <Command className="h-2.5 w-2.5 opacity-70" />/
            </kbd>
          )}
        </div>
      </div>

      {/* Floating Dropdown Overlay (zero layout shift below search bar) */}
      {isOpen && (
        <div
          id="dhan-search-listbox"
          role="listbox"
          className="absolute left-0 right-0 top-[calc(100%+6px)] z-50 overflow-hidden rounded-xl border border-gray-200 bg-white shadow-2xl dark:border-white/10 dark:bg-[#16181F]"
        >
          {/* Multi-Asset Categorization Tabs */}
          <div className="flex items-center gap-1 overflow-x-auto border-b border-gray-100 px-2.5 py-2 dark:border-white/10">
            {ASSET_CATEGORIES.map((tab) => {
              const active = category === tab;
              const count = categoryCounts[tab];
              return (
                <button
                  key={tab}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    setCategory(tab);
                  }}
                  className={[
                    "inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors",
                    active
                      ? "bg-[#6C3CE9] text-white"
                      : "text-gray-600 hover:bg-gray-100 dark:text-[#9CA3AF] dark:hover:bg-white/5 dark:hover:text-[#F3F4F6]",
                  ].join(" ")}
                >
                  <span>{tab}</span>
                  <span
                    className={[
                      "font-mono text-[10px] tabular-nums",
                      active ? "text-white/85" : "text-gray-400 dark:text-[#6B7280]",
                    ].join(" ")}
                  >
                    {count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Result Rows */}
          <div className="max-h-[368px] overflow-y-auto p-1.5">
            {visibleResults.length === 0 ? (
              <div className="flex h-24 items-center justify-center text-xs text-gray-500 dark:text-[#9CA3AF]">
                {isLoading
                  ? "Searching instruments…"
                  : `No matches in ${category} for "${query}". Try "Maggi", "RELIANCE", or "NIFTY".`}
              </div>
            ) : (
              visibleResults.map((item, idx) => {
                const isActive = idx === activeIndex;
                const isPositive = (item.changePct ?? 0) >= 0;
                const inWatchlist = activeWatchlistSet.has(item.symbol);

                return (
                  <button
                    key={item.symbol}
                    id={`dhan-search-opt-${idx}`}
                    ref={(el) => {
                      rowRefs.current[idx] = el;
                    }}
                    type="button"
                    role="option"
                    aria-selected={isActive}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      handleSelect(item);
                    }}
                    className={[
                      "group flex h-[54px] w-full items-center justify-between gap-3 rounded-lg px-2.5 text-left transition-colors",
                      isActive
                        ? "bg-[#6C3CE9]/12 ring-1 ring-[#6C3CE9]/40 dark:bg-[#1E1B2E]"
                        : "hover:bg-gray-50 dark:hover:bg-white/[0.04]",
                    ].join(" ")}
                  >
                    {/* Left: Ticker, Exchange, Brand Match tag, Company Name */}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate font-mono text-[13px] font-bold tracking-tight text-gray-900 dark:text-[#F3F4F6]">
                          {item.ticker}
                        </span>
                        <span
                          className={[
                            "shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide",
                            item.exchange === "BSE"
                              ? "bg-amber-500/15 text-amber-600 dark:text-[#F2994A]"
                              : "bg-[#6C3CE9]/15 text-[#6C3CE9] dark:text-[#C4B5FD]",
                          ].join(" ")}
                        >
                          {item.exchange}
                        </span>
                        {item.brandMatch && (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#6C3CE9]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#6C3CE9] dark:bg-[#6C3CE9]/25 dark:text-[#DDD6FE]">
                            <Sparkles className="h-2.5 w-2.5" />
                            Brand match · {item.brandMatch}
                          </span>
                        )}
                      </div>
                      <p className="truncate text-[11.5px] text-gray-500 dark:text-[#9CA3AF]">
                        {item.name}
                      </p>
                    </div>

                    {/* Right: Tabular Live Price, % Change, Quick + Watchlist button */}
                    <div className="flex shrink-0 items-center gap-3">
                      <div className="w-24 text-right font-mono tabular-nums">
                        <div className="text-[12.5px] font-bold text-gray-900 dark:text-[#F3F4F6]">
                          {formatInr(item.price)}
                        </div>
                        {item.changePct !== null && item.changePct !== undefined ? (
                          <div
                            className={[
                              "inline-flex items-center justify-end gap-0.5 text-[11px] font-semibold",
                              isPositive ? "text-[#00B386]" : "text-[#EB5757]",
                            ].join(" ")}
                          >
                            {isPositive ? (
                              <TrendingUp className="h-2.5 w-2.5" />
                            ) : (
                              <TrendingDown className="h-2.5 w-2.5" />
                            )}
                            {isPositive ? "+" : ""}
                            {item.changePct.toFixed(2)}%
                          </div>
                        ) : (
                          <div className="text-[10.5px] text-gray-400">--</div>
                        )}
                      </div>

                      <span
                        role="button"
                        tabIndex={-1}
                        aria-label={inWatchlist ? "Remove from watchlist" : "Add to watchlist"}
                        title={inWatchlist ? "In Watchlist" : "+ Watchlist"}
                        onMouseDown={(e) => handleWatchlistClick(e, item)}
                        className={[
                          "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border transition-colors",
                          inWatchlist
                            ? "border-[#00B386]/50 bg-[#00B386]/15 text-[#00B386]"
                            : "border-gray-200 bg-white text-gray-500 hover:border-[#6C3CE9] hover:text-[#6C3CE9] dark:border-white/10 dark:bg-[#0D0E12] dark:text-[#9CA3AF] dark:hover:border-[#6C3CE9] dark:hover:text-white",
                        ].join(" ")}
                      >
                        {inWatchlist ? (
                          <Check className="h-3.5 w-3.5" />
                        ) : (
                          <Plus className="h-3.5 w-3.5" />
                        )}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>

          {/* Footer Keyboard Legend */}
          <div className="flex items-center justify-between border-t border-gray-100 bg-gray-50/70 px-3 py-1.5 text-[10.5px] text-gray-500 dark:border-white/10 dark:bg-[#0D0E12]/70 dark:text-[#9CA3AF]">
            <span>Type a ticker, company, or brand (e.g. Maggi, Tanishq, Fevicol)</span>
            <span className="hidden sm:inline font-mono">↑↓ Navigate · ↵ Open · Esc Close</span>
          </div>
        </div>
      )}
    </div>
  );
};

export default DhanSearchBar;
