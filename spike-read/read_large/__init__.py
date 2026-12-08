"""THROWAWAY test, never merged. Reads one fixed file (the "large" case in shared_code/reading.py). Takes no input."""
import azure.functions as func

from shared_code import parent


def main(req: func.HttpRequest) -> func.HttpResponse:
    return parent.respond("large")
