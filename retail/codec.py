import json


def dump(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _invalid_number(_):
    raise ValueError("invalid number")


def loads(text):
    """JSON with no duplicate keys, non-finite numbers or unpaired surrogates."""
    data = json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_number)
    # Also rejects exponents that have overflowed a Python float.
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return data
