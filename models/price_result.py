from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class PriceResult:
    site: str
    product_name: str
    price: float          # Numeric TRY value
    price_str: str        # Display string e.g. "45.999 TL"
    url: str
    scraped_at: datetime = field(default_factory=datetime.now)
    seller: str = ""
    in_stock: bool = True
