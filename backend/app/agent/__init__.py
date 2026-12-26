"""Toof's engine carried into NAVI.

A conversation is made of turns. In a turn the model (the local brain, or a hosted model when keys exist) asks for tools; the
server runs them, keeps the ledger, decides what happens at once and what waits for a "yes", and writes the outcomes.
"""
