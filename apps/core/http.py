def wants_json(request):
    return request.get_preferred_type(["text/html", "application/json"]) == "application/json"
