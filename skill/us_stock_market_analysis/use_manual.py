name = "us_stock_market_analysis"
description = "Analyze U.S. stock market quotes and return structured Chinese analysis."


def return_prompt() -> str:
    return (
        "You are inside the us_stock_market_analysis skill. "
        "This skill serves Chinese users who want structured analysis of U.S. stocks and market trends. "
        "Prefer ticker symbols when available. If the user provides a company name, resolve the symbol first. "
        "If the user asks about a sector, theme, or market focus, provide market snapshot, relevant indices, and representative stocks when possible. "
        "The response should emphasize data timestamp, price movement, volume, volatility, period performance, and risk warnings. "
        "All user-facing analysis content should be in Chinese, objective, and clearly state that it is for reference only and not investment advice."
    )
