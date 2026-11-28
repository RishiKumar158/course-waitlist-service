"""Course waitlist service: enrollment, drop, and FIFO waitlist promotion for one offering.

Layers (dependencies point inward only):
    api, infrastructure  ->  application  ->  domain
    main.py is the composition root that wires concrete adapters together.
"""
