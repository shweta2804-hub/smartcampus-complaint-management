"""Business-logic service layer (Phase 9).

Routers stay thin: they validate *who* may call (RBAC) and delegate *what*
happens to the services here. The assignment service owns routing, staff
selection, history and audit for complaint assignment.
"""
