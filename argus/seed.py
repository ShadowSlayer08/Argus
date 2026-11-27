"""Offline demo fixtures for `seed-demo`.

Synthetic headlines (NOT real reporting) crafted to exercise the whole
pipeline with zero network: multiple sectors, a spread of clusters for the
bias view, entity hits, and enough indicator keywords that several I&W
indicators cross threshold and momentum shows movement.
"""

DEMO_ARTICLES = [
    # --- defence / LAC build-up (fires LAC-BUILDUP) ---
    {"title": "PLA steps up troop buildup near Ladakh along the LAC",
     "summary": "Fresh PLA troop movements and new border infrastructure reported near Galwan and Tawang; Indian Army on alert.",
     "source": "The Hindu", "cluster": "in-mainstream", "country": "IN",
     "reliability": "B", "hours_ago": 6,
     "link": "https://demo.local/lac-buildup-1"},
    {"title": "Satellite images show new PLA border infrastructure near Tawang",
     "summary": "OSINT analysis of Arunachal sector shows expanded troop facilities and roads on the Chinese side.",
     "source": "Bellingcat", "cluster": "osint", "country": "INTL",
     "reliability": "B", "hours_ago": 20,
     "link": "https://demo.local/lac-buildup-2"},
    {"title": "Indian Army reinforces forward posts as PLA troop movements continue near LAC",
     "summary": "India moves additional troops to Ladakh amid continued PLA activity along the border.",
     "source": "Indian Express", "cluster": "in-mainstream", "country": "IN",
     "reliability": "B", "hours_ago": 30,
     "link": "https://demo.local/lac-buildup-3"},
    {"title": "Global Times: India's border posturing 'provocative', PLA ready near LAC",
     "summary": "Chinese state media frames Indian troop deployment near the LAC as escalation.",
     "source": "Global Times", "cluster": "state-china", "country": "CN",
     "reliability": "D", "hours_ago": 19,
     "link": "https://demo.local/lac-buildup-4"},
    {"title": "DRDO test-fires new hypersonic missile in milestone trial",
     "summary": "India's DRDO conducts a successful test-fire of a hypersonic missile, boosting deterrence.",
     "source": "The Print", "cluster": "in-mainstream", "country": "IN",
     "reliability": "B", "hours_ago": 50,
     "link": "https://demo.local/drdo-hypersonic"},

    # --- cyber / ransomware on Indian finance (fires RANSOM-FININST) ---
    {"title": "Ransomware gang claims attack on Indian bank, UPI outage reported",
     "summary": "Lockbit-linked actors claim a ransomware breach at an Indian bank; payment and UPI outage reported.",
     "source": "BleepingComputer", "cluster": "cyber-news", "country": "INTL",
     "reliability": "B", "hours_ago": 10,
     "link": "https://demo.local/ransom-bank-1"},
    {"title": "RBI warns banks after ransomware hits payment processor",
     "summary": "The RBI issued an advisory to Indian banks and NBFCs following a ransomware-driven outage at a payment processor.",
     "source": "Economic Times", "cluster": "in-economy", "country": "IN",
     "reliability": "B", "hours_ago": 28,
     "link": "https://demo.local/ransom-bank-2"},

    # --- cyber CTI (espionage / APTs) ---
    {"title": "APT41 espionage campaign targets Indian critical infrastructure",
     "summary": "Researchers detail an APT41 espionage operation using zero-day malware against critical infrastructure in India; China nexus suspected.",
     "source": "Cisco Talos", "cluster": "cti-vendor", "country": "US",
     "reliability": "A", "hours_ago": 14,
     "link": "https://demo.local/apt41-india"},
    {"title": "Sidewinder APT linked to phishing attacks on South Asian governments",
     "summary": "A Sidewinder phishing and malware campaign targeted government targets across South Asia, including Pakistan and India.",
     "source": "Unit 42", "cluster": "cti-vendor", "country": "US",
     "reliability": "A", "hours_ago": 40,
     "link": "https://demo.local/sidewinder"},
    {"title": "Lazarus group steals crypto in supply chain attack on exchanges",
     "summary": "North Korea's Lazarus deployed malware in a supply chain attack against crypto exchanges worldwide.",
     "source": "The Record", "cluster": "cyber-news", "country": "US",
     "reliability": "A", "hours_ago": 42,
     "link": "https://demo.local/lazarus-crypto"},

    # --- economy / rupee stress (fires RUPEE-STRESS) ---
    {"title": "Indian rupee hits record low as inflation surges, FII outflow accelerates",
     "summary": "The Indian rupee touched a record low amid rising inflation and accelerating FII outflow.",
     "source": "LiveMint", "cluster": "in-economy", "country": "IN",
     "reliability": "B", "hours_ago": 8,
     "link": "https://demo.local/rupee-1"},
    {"title": "Analysts warn of rate hike as rupee stress deepens",
     "summary": "Economists expect a rate hike from the RBI as the Indian rupee faces sustained inflation pressure.",
     "source": "Business Standard", "cluster": "in-economy", "country": "IN",
     "reliability": "B", "hours_ago": 26,
     "link": "https://demo.local/rupee-2"},
    {"title": "Foreign investors pull out of India; rupee downgrade fears mount",
     "summary": "FII outflow from Indian markets spurs fears of a rupee downgrade as inflation stays elevated.",
     "source": "NPR World", "cluster": "intl-western", "country": "US",
     "reliability": "B", "hours_ago": 44,
     "link": "https://demo.local/rupee-3"},

    # --- economy / semiconductor supply (fires SEMI-SUPPLY) ---
    {"title": "China weighs rare earth export ban amid chip supply chain tensions",
     "summary": "Beijing signals a possible rare earth export ban, threatening the global chip supply chain.",
     "source": "Global Times", "cluster": "state-china", "country": "CN",
     "reliability": "D", "hours_ago": 18,
     "link": "https://demo.local/semi-1"},
    {"title": "India pushes semiconductor fab plans as global chip supply chain shifts",
     "summary": "India accelerates semiconductor fab incentives to secure the chip supply chain.",
     "source": "Economic Times", "cluster": "in-economy", "country": "IN",
     "reliability": "B", "hours_ago": 36,
     "link": "https://demo.local/semi-2"},

    # --- info war (fires INFLUENCE-OP) ---
    {"title": "Researchers expose coordinated inauthentic bot network targeting Indian elections",
     "summary": "A coordinated inauthentic bot network spread disinformation around Indian elections; foreign interference suspected.",
     "source": "The Wire", "cluster": "in-left", "country": "IN",
     "reliability": "C", "hours_ago": 12,
     "link": "https://demo.local/influence-1"},
    {"title": "Deepfake disinformation campaign spreads ahead of state polls in India",
     "summary": "A deepfake-driven disinformation campaign circulated ahead of state polls, raising foreign interference concerns.",
     "source": "Swarajya", "cluster": "in-right", "country": "IN",
     "reliability": "C", "hours_ago": 34,
     "link": "https://demo.local/influence-2"},

    # --- geopolitics / Indo-Pak (PAK-ESCALATION stays below threshold) ---
    {"title": "Ceasefire violation reported along LoC; infiltration bid foiled",
     "summary": "Indian forces foiled a cross-border infiltration after a ceasefire violation along the LoC near PoK.",
     "source": "Hindustan Times", "cluster": "in-mainstream", "country": "IN",
     "reliability": "B", "hours_ago": 22,
     "link": "https://demo.local/pak-1"},
    {"title": "Cross-border terror infrastructure intact in PoK, says report",
     "summary": "A new report says cross-border terror infrastructure in PoK remains active, raising India's concerns.",
     "source": "Swarajya", "cluster": "in-right", "country": "IN",
     "reliability": "C", "hours_ago": 60,
     "link": "https://demo.local/pak-2"},

    # --- geopolitics / Quad ---
    {"title": "Quad summit reaffirms Indo-Pacific commitment; India, US deepen ties",
     "summary": "The Quad summit underscored Indo-Pacific cooperation as India and the United States advanced bilateral diplomacy.",
     "source": "The Diplomat", "cluster": "intl-strategic", "country": "INTL",
     "reliability": "B", "hours_ago": 16,
     "link": "https://demo.local/quad-summit"},

    # --- internal politics ---
    {"title": "Parliament passes ordinance amid opposition protest in Lok Sabha",
     "summary": "The ordinance cleared Parliament as Congress and BJP clashed during a Lok Sabha protest in New Delhi.",
     "source": "NDTV", "cluster": "in-mainstream", "country": "IN",
     "reliability": "C", "hours_ago": 24,
     "link": "https://demo.local/parliament"},

    # --- financial crime ---
    {"title": "ED probes hawala network linked to shell company money laundering",
     "summary": "India's ED is probing a hawala network tied to shell company money laundering and wire fraud.",
     "source": "The Hindu", "cluster": "in-mainstream", "country": "IN",
     "reliability": "B", "hours_ago": 38,
     "link": "https://demo.local/hawala"},

    # --- tech ---
    {"title": "India's AI startup race heats up to build a sovereign LLM on homegrown GPUs",
     "summary": "Indian startups push to build a sovereign LLM using artificial intelligence on domestic GPUs.",
     "source": "MIT Tech Review", "cluster": "tech-trade", "country": "US",
     "reliability": "B", "hours_ago": 30,
     "link": "https://demo.local/ai-llm-india"},
    {"title": "Quantum computing breakthrough could reshape semiconductor design",
     "summary": "A new quantum computing result may change how next-generation semiconductors and chips are designed.",
     "source": "Wired", "cluster": "tech-trade", "country": "US",
     "reliability": "B", "hours_ago": 70,
     "link": "https://demo.local/quantum"},

    # --- semantic-recall probe: clearly LAC-relevant, but carries NONE of the
    # LAC-BUILDUP keywords (pla/lac/ladakh/troop/galwan/tawang). Classifies into
    # defence_security via "Indian Army". Hybrid retrieval should surface it for
    # the LAC judgment; keyword-only retrieval cannot. (see plan B, evaluation)
    {"title": "Indian Army bolsters high-altitude readiness as Chinese activity grows along the northern frontier",
     "summary": "Indian Army units stepped up winter logistics and surveillance in the high Himalayas after fresh Chinese forward deployments were reported along the contested northern frontier.",
     "source": "ORF", "cluster": "in-thinktank", "country": "IN",
     "reliability": "B", "hours_ago": 15,
     "link": "https://demo.local/himalaya-frontier"},
]
