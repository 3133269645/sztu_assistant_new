import json
import re

def extract_body_json(log_text: str) -> dict:
    """
    从日志文本中提取 body 后面的 JSON，并解析为 dict
    """
    # 1. 定位 body 后的第一个 {
    match = re.search(r'\bbody\s*(\{)', log_text)
    if not match:
        raise ValueError("未找到 body JSON 起始位置")

    start_index = match.start(1)

    # 2. 使用括号计数，精确截取完整 JSON
    brace_count = 0
    end_index = None

    for i in range(start_index, len(log_text)):
        if log_text[i] == '{':
            brace_count += 1
        elif log_text[i] == '}':
            brace_count -= 1
            if brace_count == 0:
                end_index = i + 1
                break

    if end_index is None:
        raise ValueError("JSON 括号不完整，无法解析")

    json_str = log_text[start_index:end_index]

    # 3. 校验并解析 JSON
    return json.loads(json_str)


if __name__ == "__main__":
    log_text = """

08-01-2026 03:19:07.841|DubboServerHandler-192.168.41.12:11002-thread-19|INFO|695f2202813d633502a74c476db461f3||HttpClientUtil.postJson|695f2202d76682243be68e60, fixed_investment_backtest_service, console log output:[requestUrl http://192.168.192.183:5001/backtest/run-strategy, head [Content-Type: application/json, traceId: 695f2202813d633502a74c476db461f3], body {"config":{"adj_type":"PRE","benchmark":"GSPC","commission":0.3,"commission_type":"FIXED","duration":{"begin":"2015-07-01","end":"2025-07-01"},"initial_assets":0,"market_type":"SECURITY","slip_page":0.0025},"product_collect":{"product_types":["ETF"]},"trade_model":{"invest_amount":500,"name":"FIXED_INVEST","periods":[{"days":[1],"direction":"BEGIN_TO_END","every":1,"name":"MONTH_TH"}],"targets":[{"ticker":"VOO","weight":1}]}}]
    "price_cur":559.71998}]},{"time":"2025-06-26","cash":334.7002699999999,"total_asset":115985.43182,"positions":[{"symbol":{"code":"VOO","info_code":241985},"size":205.0,"weight":0.9971142904350313,"price_avg":290.750730390244,"price_cur":564.14991}]},{"time":"2025-06-27","cash":334.7002699999999,"total_asset":116559.44207,"positions":[{"symbol":{"code":"VOO","info_code":241985},"size":205.0,"weight":0.9971285014405011,"price_avg":290.750730390244,"price_cur":566.94996}]},{"time":"2025-06-30","cash":334.7002699999999,"total_asset":116780.85642,"positions":[{"symbol":{"code":"VOO","info_code":241985},"size":205.0,"weight":0.9971339457488113,"price_avg":290.750730390244,"price_cur":568.03003}]},{"time":"2025-07-01","cash":834.7002699999998,"total_asset":116727.55437000001,"positions":[{"symbol":{"code":"VOO","info_code":241985},"size":205.0,"weight":0.9971326370041209,"price_avg":290.750730390244,"price_cur":567.77002}]}]},"success":true,"errCode":null,"errMsg":"","errObj":null}]
"""

    body_json = extract_body_json(log_text)

    # 输出标准 JSON（格式化）
    print(json.dumps(body_json, ensure_ascii=False, indent=2))
t= {"config":{"adj_type":"PRE","benchmark":"GSPC","commission":0.3,"commission_type":"FIXED","duration":{"begin":"2015-07-01","end":"2025-07-01"},"initial_assets":100000,"market_type":"SECURITY","slip_page":0.0025},"product_collect":{"product_types":["ETF"]},"trade_model":{"invest_amount":500,"name":"FIXED_INVEST","periods":[{"days":[1],"direction":"BEGIN_TO_END","every":1,"name":"MONTH_TH"}],"targets":[{"ticker":"VOO","weight":1}]}}
print(t.get("config"))