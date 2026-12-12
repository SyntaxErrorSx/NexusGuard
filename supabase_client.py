"""Compatibility names for dormant legacy relational helpers; v4 uses nexus_storage."""
from nexus_storage import Store

def init_supabase():
    return False

def get_supabase():
    return None
