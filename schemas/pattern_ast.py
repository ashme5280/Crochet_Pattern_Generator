from enum import Enum
from typing import Annotated, Literal, Union
from pydantic import BaseModel, Field, model_validator


class Terminology(str, Enum):
    US = "US"
    UK = "UK"


class ConstructionType(str, Enum):
    IN_THE_ROUND = "in_the_round"
    JOINED_ROUNDS = "joined_rounds"          # slip stitch end of round
    CONTINUOUS_ROUNDS = "continuous_rounds"  # no slip stitch when worked end of round
    TURNED_ROWS = "turned_rows"              # rows worked back and forth, turning work
    TAPESTRY_BLO = "tapestry_blo"            # each row worked one direction, cut/carry yarn


class LoopType(str, Enum):
    BOTH = "both"
    BLO = "blo"
    FLO = "flo"
    TLO = "third-loop-only"
    POST_FRONT = "fp"
    POST_BACK = "bp"


class CanonicalStitchCode(str, Enum):
    """Canonical internal stitch codes normalized to US terminology."""
    MR = "mr"               # Magic ring (produces 0 base stitches; stitches worked into it follow)
    CH = "ch"               # Chain (+1 stitch per count)
    SLST = "slst"           # Slip stitch (+1 or 0 if joining)
    SC = "sc"               # Single crochet (+1)
    HDC = "hdc"             # Half double crochet (+1)
    DC = "dc"               # Double crochet (+1)
    TR = "tr"               # Treble crochet (+1)
    DTR = "dtr"             # Double treble (+1)
    INC = "inc"             # Standard 2-st increase (+2)
    INC3 = "inc3"           # 3-st increase (+3)
    DEC = "dec"             # Standard 2-to-1 decrease (+1 resulting stitch)
    INVDEC = "invdec"       # Invisible decrease (+1 resulting stitch)
    DEC3 = "dec3"           # 3-to-1 decrease (+1 resulting stitch)
    SK = "sk"               # Skip stitch (consumes base st, produces 0)
    BOBBLE = "bobble"       # Bobble / popcorn (+1)
    CLUSTER = "cluster"     # Cluster (+1)
    VSTITCH = "v-stitch"    # V-Stitch dc - ch1 - dc (+3)


# Resulting stitch count multiplier per stitch code
STITCH_YIELD: dict[CanonicalStitchCode, int] = {
    CanonicalStitchCode.MR: 0,
    CanonicalStitchCode.CH: 1,
    CanonicalStitchCode.SLST: 1,
    CanonicalStitchCode.SC: 1,
    CanonicalStitchCode.HDC: 1,
    CanonicalStitchCode.DC: 1,
    CanonicalStitchCode.TR: 1,
    CanonicalStitchCode.DTR: 1,
    CanonicalStitchCode.INC: 2,
    CanonicalStitchCode.INC3: 3,
    CanonicalStitchCode.DEC: 1,
    CanonicalStitchCode.INVDEC: 1,
    CanonicalStitchCode.DEC3: 1,
    CanonicalStitchCode.SK: 0,
    CanonicalStitchCode.BOBBLE: 1,
    CanonicalStitchCode.CLUSTER: 1,
    CanonicalStitchCode.VSTITCH: 3,
}


class StitchToken(BaseModel):
    kind: Literal["stitch"] = "stitch"
    code: CanonicalStitchCode
    count: int = Field(default=1, ge=1, description="Number of times to execute this stitch sequentially")
    loop: LoopType = LoopType.BOTH
    color: str | None = Field(default=None, description="Color label e.g. 'MC', 'CC1', or hex")
    is_join: bool = Field(default=False, description="True if slst is purely joining a round and doesn't add to stitch count")

    def resulting_stitches(self) -> int:
        if self.code == CanonicalStitchCode.SLST and self.is_join:
            return 0
        return STITCH_YIELD[self.code] * self.count


class RepeatToken(BaseModel):
    kind: Literal["repeat"] = "repeat"
    times: int = Field(ge=1, description="Number of times to repeat the sequence")
    sequence: list[StitchToken]

    def resulting_stitches(self) -> int:
        return sum(st.resulting_stitches() for st in self.sequence) * self.times


InstructionToken = Annotated[
    Union[StitchToken, RepeatToken],
    Field(discriminator="kind"),
]


class RowAST(BaseModel):
    row_number: int = Field(ge=1)
    row_label: str = Field(description="e.g., 'Rnd 1', 'Row 14', 'Rnd 4-8'")
    tokens: list[InstructionToken]
    expected_stitch_count: int | None = Field(
        default=None,
        ge=0,
        description="Total stitch count stated at end of row in parentheses, e.g., (24)",
    )
    turning_chain: int = Field(default=0, ge=0)
    directional_side: Literal["RS", "WS", "neutral"] = "neutral"
    notes: str | None = None
    parse_warning: str | None = Field(
        default=None,
        description="Populated automatically if computed stitch count disagrees with expected_stitch_count",
    )

    @model_validator(mode="after")
    def verify_stitch_math(self) -> "RowAST":
        computed = sum(token.resulting_stitches() for token in self.tokens)
        if self.expected_stitch_count is not None and computed != self.expected_stitch_count:
            self.parse_warning = (
                f"Math mismatch: tokens yield {computed} sts, but pattern states ({self.expected_stitch_count})."
            )
        return self


class SupplyItem(BaseModel):
    item_type: Literal["yarn", "hook", "notion"]
    name: str
    color_code: str | None = None
    pill_color: str | None = Field(
            default=None,
            description="Matching short row color label (e.g., 'Yellow' for BUTTERCUP, 'Lt Green' for KEYLIME)",
        )
    yarn_weight: str | None = Field(default=None, description="e.g., 'Worsted (4)', 'DK (3)'")
    quantity: float | None = None
    unit: str | None = Field(default=None, description="e.g., 'yards', 'grams', 'mm', 'pcs'")


class SectionAST(BaseModel):
    name: str = Field(description="e.g., 'Head', 'Left Arm', 'Body'")
    construction_type: ConstructionType = ConstructionType.IN_THE_ROUND
    make_quantity: int = Field(default=1, ge=1, description="e.g., 2 for ears/arms")
    rows: list[RowAST]


class YarnSnapshot(BaseModel):
    brand: str
    line: str | None = None
    colorway: str
    weight: str | None = None
    skein_yards: float | None = None
    skein_grams: float | None = None


class ColorSpec(BaseModel):
    name: str = Field(description="Short color label used in row pills, e.g., 'Tan', 'Teal', 'Lt Green'")
    display_name: str | None = Field(default=None, description="Optional customized name")
    aliases: list[str] = Field(
        default_factory=list,
        description="Brand colorway names in this specific pattern that map to this pill (e.g., ['Light Taupe', 'ANTIQUETEAL'])",
    )
    bg_hex: str = Field(default="#e5e7eb", description="Hex background color for the pill badge")
    text_hex: str = Field(default="#111827", description="High-contrast hex text color (#111827 or #FFFFFF)")
    yarn_code: str | None = Field(default=None, description="Optional yarn brand/colorway code")

    # --- New fields for YarnAPI overrides ---
    source: Literal["yarn_api", "custom_hex"] = Field(
        default="custom_hex",
        description="Whether this color came from YarnAPI or a manual hex picker",
    )
    yarn_id: str | None = Field(
        default=None,
        description="Primary key / ID from YarnAPI catalog, if selected",
    )
    yarn_snapshot: YarnSnapshot | None = Field(
        default=None,
        description="Cached yarn metadata so supplies list & chart render without extra API calls",
    )

class ParsedPatternDocument(BaseModel):
    title: str
    designer: str | None = None
    source_terminology: Terminology = Terminology.US
    default_stitch: str | None = Field(
        default=None,
        description="Primary uniform stitch used across the pattern (e.g., 'BLO sc'), if stated",
    )
    pattern_note: str | None = Field(
        default=None,
        description="Global construction note (e.g., 'Unless otherwise noted, all stitches are worked in BLO sc, right-to-left.')",
    )
    colors: list[ColorSpec] = Field(
        default_factory=list,
        description="Color palette with display hex codes for every yarn color in the pattern",
    )
    base_hook_mm: float | None = None
    base_yarn_weight: str | None = None
    base_gauge_sts: float | None = None
    base_gauge_rows: float | None = None
    supplies: list[SupplyItem]
    sections: list[SectionAST]
