"""Scientific output parsers (WP-25). Each parser reads a raw simulation output file and
returns a JSON-safe dict with an explicit convergence/validity status, unit conversions
declared, and a link back to the raw file (path + sha256) for provenance."""
