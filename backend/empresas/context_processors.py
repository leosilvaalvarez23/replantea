def empresa(request):
    return {"empresa": getattr(request, "empresa", None)}
