#!/usr/bin/env python3
"""
Spec Parser - Extract structured data from Mac product names
"""

import re
from typing import Dict, Optional


class SpecParser:
    """Parse Mac specifications from product names"""

    # Product lines other than MacBook, in the casing Apple uses.
    DESKTOP_MODEL_TYPES = [
        (r'\bMac\s*mini\b', 'Mac mini'),
        (r'\biMac\b', 'iMac'),
        (r'\bMac\s*Studio\b', 'Mac Studio'),
        (r'\bMac\s*Pro\b', 'Mac Pro'),
    ]

    def __init__(self):
        # Regex patterns for extracting specs
        self.patterns = {
            # \b keeps "M6" out of "M60" and "Pro" out of "Promotion".
            'chip': r'\b(M[1-9]|A1[89])(?:\s*(Pro|Max|Ultra)\b)?',
            'screen': r'(\d+(?:\.\d+)?)[\s-]*(?:inch|"|\'\')',
            'cpu': r'(\d+)\s*(?:CPU|core\s*CPU|C)',
            'gpu': r'(\d+)\s*(?:GPU|core\s*GPU|G)',
            'ram': r'(\d+)\s*GB(?!\s*SSD)',
            'storage': r'(\d+)\s*(?:GB|TB)(?:\s*SSD)?',
            'year': r'(20\d{2})',
        }

    def parse(self, product_name: str) -> Dict:
        """
        Parse a Mac product name and extract structured specs

        Args:
            product_name: Raw product name from shop

        Returns:
            Dictionary with parsed specs
        """
        if not product_name:
            return {}

        # Normalize name
        name = product_name.strip()

        # Extract model type
        model_type = self._extract_model_type(name)

        # Extract chip
        chip_info = self._extract_chip(name)

        # Extract screen size
        screen_size = self._extract_screen_size(name)

        # Extract CPU cores
        cpu_cores = self._extract_cpu_cores(name)

        # Extract GPU cores
        gpu_cores = self._extract_gpu_cores(name)

        # Extract RAM
        ram_gb = self._extract_ram(name)

        # Extract storage
        storage_info = self._extract_storage(name)

        # Extract year
        year = self._extract_year(name)

        # Generate clean model name
        clean_name = self._generate_clean_name(
            model_type, chip_info, screen_size, cpu_cores, gpu_cores, ram_gb, storage_info
        )

        # Generate unique ID
        product_id = self._generate_id(chip_info, model_type, screen_size, ram_gb, storage_info)

        return {
            'id': product_id,
            'model_type': model_type,
            'chip': chip_info['chip'],
            'chip_variant': chip_info['variant'],
            'screen_size': screen_size,
            'cpu_cores': cpu_cores,
            'gpu_cores': gpu_cores,
            'ram_gb': ram_gb,
            'storage_gb': storage_info['gb'],
            'storage_display': storage_info['display'],
            'year': year,
            'clean_name': clean_name,
            'raw_name': product_name,
        }

    # "Pro Max" before "Pro"; the generation may carry an "e" (16e, 17e)
    # or an "s" (5s), or be a name (Air, Duo, SE).
    IPHONE_MODEL_PATTERN = re.compile(
        r'\biPhone\s+(\d{1,2}[es]?|Air|Duo|SE|XR|XS|X)(?:\s+(Pro\s*Max|Pro|Plus|mini))?\b',
        re.IGNORECASE,
    )
    IPHONE_NAMED_MODELS = {'air': 'Air', 'duo': 'Duo', 'se': 'SE', 'xr': 'XR', 'xs': 'XS', 'x': 'X'}
    IPHONE_VARIANTS = {'pro max': 'Pro Max', 'promax': 'Pro Max', 'pro': 'Pro', 'plus': 'Plus', 'mini': 'mini'}

    def parse_iphone(self, product_name: str) -> Dict:
        """Parse an iPhone listing name ("Điện thoại iPhone 17 Pro Max 256GB
        | Chính hãng") into the same specs shape parse() returns. iPhones
        have no chip, RAM or screen choice to compare, so those stay None."""
        if not product_name:
            return {}
        name = product_name.strip()

        model_type = 'iPhone'
        generation = None
        match = self.IPHONE_MODEL_PATTERN.search(name)
        if match:
            base = match.group(1).lower()
            base = self.IPHONE_NAMED_MODELS.get(base, base)
            model_type = f"iPhone {base}"
            if match.group(2):
                model_type += ' ' + self.IPHONE_VARIANTS[re.sub(r'\s+', ' ', match.group(2).lower())]
            digits = re.match(r'\d+', base)
            generation = int(digits.group()) if digits else None

        # The last size in the name is the storage ("iPhone 17e 512 GB").
        storage = {'gb': None, 'display': None}
        sizes = re.findall(r'(\d+)\s*(GB|TB)\b', name, re.IGNORECASE)
        if sizes:
            value, unit = int(sizes[-1][0]), sizes[-1][1].upper()
            storage = {'gb': value * 1024 if unit == 'TB' else value, 'display': f"{value}{unit}"}

        slug = re.sub(r'[^a-z0-9]+', '-', model_type.lower()).strip('-')
        product_id = f"{slug}-{storage['display'].lower()}" if storage['display'] else slug

        return {
            'id': product_id,
            'model_type': model_type,
            'generation': generation,
            'chip': None,
            'chip_variant': None,
            'screen_size': None,
            'cpu_cores': None,
            'gpu_cores': None,
            'ram_gb': None,
            'storage_gb': storage['gb'],
            'storage_display': storage['display'],
            'year': None,
            'clean_name': f"{model_type} {storage['display']}" if storage['display'] else model_type,
            'raw_name': product_name,
        }

    def _extract_model_type(self, name: str) -> str:
        """Extract the product line: MacBook Air/Pro/Neo, Mac mini, iMac,
        Mac Studio, Mac Pro."""
        # Desktops first: "Mac mini M5 Pro" must not fall through to the
        # bare "pro" check below and become a MacBook Pro.
        for pattern, model_type in self.DESKTOP_MODEL_TYPES:
            if re.search(pattern, name, re.IGNORECASE):
                return model_type
        # Prefer the word right after "MacBook": a bare substring check
        # misfiles "MacBook Neo 13 inch A18 Pro" as a MacBook Pro.
        match = re.search(r'MacBook\s+(Air|Pro|Neo)\b', name, re.IGNORECASE)
        if match:
            return f"MacBook {match.group(1).capitalize()}"
        name_lower = name.lower()
        if 'air' in name_lower:
            return 'MacBook Air'
        elif 'pro' in name_lower:
            return 'MacBook Pro'
        return 'MacBook'

    def _extract_chip(self, name: str) -> Dict:
        """Extract chip (M1-M6..., A18) and variant (Pro, Max, Ultra)"""
        match = re.search(self.patterns['chip'], name, re.IGNORECASE)
        if match:
            chip = match.group(1).upper()
            variant = match.group(2).title() if match.group(2) else None
            full_chip = f"{chip} {variant}" if variant else chip
            return {'chip': chip, 'variant': variant, 'full': full_chip}
        return {'chip': None, 'variant': None, 'full': None}

    def _extract_screen_size(self, name: str) -> Optional[str]:
        """Extract screen size (13, 14, 15, 16 inch)"""
        match = re.search(self.patterns['screen'], name)
        if match:
            return f"{match.group(1)}\""
        # Shops also write the size bare, straight after the model type —
        # CellphoneS lists "MacBook Pro 14 M5 10CPU ...", "MacBook Pro PROLED
        # XDR 14 M5 PRO ..." and "iMac 24 2026 M6 ...". The lookahead keeps
        # "MacBook Pro 16GB" or "MacBook Air 13.6" from matching.
        match = re.search(
            r'(?:MacBook\s+(?:Air|Pro|Neo)(?:\s+PROLED\s+XDR)?\s+(1[3-6])|\biMac\s+(2[4-9]))(?![\w.])',
            name, re.IGNORECASE,
        )
        if match:
            return f"{match.group(1) or match.group(2)}\""
        return None

    def _extract_cpu_cores(self, name: str) -> Optional[int]:
        """Extract CPU core count"""
        # Look for patterns like "10CPU", "10 CPU", "10 core CPU", "10C".
        # ShopDunk writes "15-core" / "15‑core" (non-breaking hyphen).
        patterns = [
            r'(\d+)\s*CPU',
            r'(\d+)[\s‑-]*core\s*CPU',
            r'(\d+)\s*C(?:PU)?(?:\s|,|$)',
        ]

        for pattern in patterns:
            match = re.search(pattern, name, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return None

    def _extract_gpu_cores(self, name: str) -> Optional[int]:
        """Extract GPU core count"""
        # Look for patterns like "10GPU", "10 GPU", "10 core GPU", "10G"; see
        # _extract_cpu_cores for the hyphen variants.
        patterns = [
            r'(\d+)\s*GPU',
            r'(\d+)[\s‑-]*core\s*GPU',
            r'(\d+)\s*G(?:PU)?(?:\s|,|$)',
        ]

        for pattern in patterns:
            match = re.search(pattern, name, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return None

    def _extract_ram(self, name: str) -> Optional[int]:
        """Extract RAM in GB"""
        # Find GB that's NOT followed by SSD (to avoid storage)
        match = re.search(r'(\d+)\s*GB(?!\s*SSD)', name, re.IGNORECASE)
        if match:
            # Sometimes there are multiple GB mentions, try to find RAM specifically
            ram_patterns = [
                r'(\d+)\s*GB\s*RAM',
                r'RAM\s*(\d+)\s*GB',
                r'(\d+)\s*GB(?!\s*SSD)',  # Fallback
            ]

            for pattern in ram_patterns:
                ram_match = re.search(pattern, name, re.IGNORECASE)
                if ram_match:
                    return int(ram_match.group(1))
        return None

    def _extract_storage(self, name: str) -> Dict:
        """Extract storage (GB or TB)"""
        # Look for storage patterns with SSD keyword first
        patterns = [
            r'(\d+)\s*TB(?:\s*SSD)?',
            r'(\d+)\s*GB\s*SSD',
            r'SSD\s*(\d+)\s*(?:GB|TB)',
        ]

        for pattern in patterns:
            match = re.search(pattern, name, re.IGNORECASE)
            if match:
                value = int(match.group(1))
                is_tb = 'TB' in match.group(0).upper()

                if is_tb:
                    return {
                        'gb': value * 1024,
                        'display': f"{value}TB"
                    }
                else:
                    return {
                        'gb': value,
                        'display': f"{value}GB"
                    }

        # Fallback: Find all GB/TB mentions and assume last one (after RAM) is storage
        # This handles formats like "16GB 512GB" where first is RAM, second is storage
        all_storage_matches = list(re.finditer(r'(\d+)\s*(GB|TB)(?!\s*RAM)', name, re.IGNORECASE))
        # A name that labels its RAM ("8GB RAM 512GB") leaves one size, which
        # can only be storage. A lone unlabeled size stays RAM: ShopDunk's
        # "MacBook Pro (M5 Pro) 14 inch ..., 24GB" names carry no storage.
        has_labeled_ram = re.search(r'\d+\s*GB\s*RAM', name, re.IGNORECASE)
        if len(all_storage_matches) >= 2 or (all_storage_matches and has_labeled_ram):
            # With 2+ matches, the last one is likely storage
            last_match = all_storage_matches[-1]
            value = int(last_match.group(1))
            unit = last_match.group(2).upper()
            if unit == 'TB':
                return {
                    'gb': value * 1024,
                    'display': f"{value}TB"
                }
            else:
                return {
                    'gb': value,
                    'display': f"{value}GB"
                }

        return {'gb': None, 'display': None}

    def _extract_year(self, name: str) -> Optional[int]:
        """Extract year (2020, 2021, etc.)"""
        match = re.search(self.patterns['year'], name)
        if match:
            return int(match.group(1))
        return None

    def _generate_clean_name(self, model_type, chip_info, screen_size,
                            cpu_cores, gpu_cores, ram_gb, storage_info):
        """Generate a clean, standardized product name"""
        parts = []

        # Model type and screen
        if model_type:
            parts.append(model_type)
        if screen_size:
            parts.append(screen_size)

        # Chip
        if chip_info['full']:
            parts.append(chip_info['full'])

        # CPU/GPU
        if cpu_cores:
            parts.append(f"{cpu_cores}C")
        if gpu_cores:
            parts.append(f"{gpu_cores}G")

        # RAM
        if ram_gb:
            parts.append(f"{ram_gb}GB")

        # Storage
        if storage_info['display']:
            parts.append(storage_info['display'])

        return ' '.join(parts) if parts else None

    def _generate_id(self, chip_info, model_type, screen_size, ram_gb, storage_info):
        """Generate unique product ID"""
        parts = []

        # Chip
        if chip_info['chip']:
            chip_id = chip_info['chip'].lower()
            if chip_info['variant']:
                chip_id += '-' + chip_info['variant'].lower()
            parts.append(chip_id)

        # Model type
        if model_type:
            if model_type == 'Mac Pro':
                parts.append('macpro')
            elif 'Air' in model_type:
                parts.append('air')
            elif 'Pro' in model_type:
                parts.append('pro')
            elif 'Neo' in model_type:
                parts.append('neo')
            elif model_type == 'Mac mini':
                parts.append('mini')
            elif model_type == 'iMac':
                parts.append('imac')
            elif model_type == 'Mac Studio':
                parts.append('studio')

        # Screen
        if screen_size:
            parts.append(screen_size.replace('"', ''))

        # RAM
        if ram_gb:
            parts.append(str(ram_gb))

        # Storage
        if storage_info['gb']:
            if storage_info['gb'] >= 1024:
                parts.append(f"{storage_info['gb']//1024}tb")
            else:
                parts.append(f"{storage_info['gb']}gb")

        return '-'.join(parts) if parts else None


def test_parser():
    """Test the spec parser"""
    parser = SpecParser()

    test_cases = [
        "MacBook Pro 14 M4 10CPU 10GPU 16GB 512GB",
        "MacBook Air 13.6 inch M3 | 8 core CPU | 8 core GPU | 8GB RAM | SSD 256GB",
        "MacBook Air M4 13 inch 2025 10CPU 10GPU 16GB 512GB",
        "MacBook Pro 16 M4 Max 16CPU 40GPU 48GB 1TB",
        "Apple MacBook Air M1 256GB 2020",
        "MacBook Pro 14 inch M3 Pro 11 core CPU 14 core GPU 18GB RAM 512GB SSD",
    ]

    print("Testing Spec Parser:")
    print("="*80)

    for test in test_cases:
        result = parser.parse(test)
        print(f"\nInput: {test}")
        print(f"ID: {result['id']}")
        print(f"Clean Name: {result['clean_name']}")
        print(f"Chip: {result['chip']} {result['chip_variant'] or ''}")
        print(f"Screen: {result['screen_size']}")
        print(f"CPU/GPU: {result['cpu_cores']}C / {result['gpu_cores']}G")
        print(f"RAM: {result['ram_gb']}GB")
        print(f"Storage: {result['storage_display']}")


if __name__ == '__main__':
    test_parser()
