"""Shared configuration error type, kept separate to avoid import cycles."""


class ConfigError(ValueError):
    """Raised when loop.toml is missing or invalid."""
