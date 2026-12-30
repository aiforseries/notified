"""Regulator "file cover" colours shared by the app and the digest PDF."""

# muted "file cover" colours per regulator (light, dark)
FILE_TABS = {
    "ICAI": ("#4A4F9C", "#A6AAEC"), "NFRA": ("#3B5B8C", "#8AA9DA"), "MCA": ("#8C5A2B", "#D9A46F"),
    "CBDT": ("#A0522D", "#E39B72"), "CBIC": ("#8A6512", "#DDB45C"), "GSTN": ("#75531F", "#D6AE72"),
    "DGFT": ("#7A6A2A", "#CDBB6E"), "SEBI": ("#7B3F6E", "#D08ABF"), "RBI": ("#2B5C8A", "#82B4E0"),
    "MoLE": ("#9A4A3A", "#E2907F"), "EPFO": ("#9A6A3A", "#E2B07F"), "ESIC": ("#8A5A5A", "#D5A0A0"),
    "MeitY": ("#4B4F9A", "#9EA2E8"), "MoF": ("#6A6A6A", "#ABABAB"), "IBBI": ("#5E4B8A", "#AE9BDB"),
    "IFSCA": ("#34698A", "#86BCDD"), "ICSI": ("#7A3B3B", "#D58888"), "CCI": ("#4F6A86", "#9CB6D2"),
    "IRDAI": ("#8A4B63", "#DD9FB6"), "PFRDA": ("#7A5A2E", "#CFA975"),
    "CERT-In": ("#3E5C76", "#93B4D1"),
}

# The themes. app.css has all their colours; these are the ones needed outside the page.
# name: (window background light, dark, PDF cover, text on it, quiet text on it, mark on it, headings on white)
THEMES = {
    "ink": ("#F6F7FA", "#11141D", "#1B2542", "#F5F6FA", "#AEB8D3", "#FF9A6B", "#2C4390"),
    "oxblood": ("#FAF7F6", "#1A1214", "#4B1724", "#FBF4F2", "#DDB4B7", "#F0B8A0", "#7A2136"),
    "graphite": ("#F7F7F7", "#131314", "#1D1D1F", "#F7F7F7", "#B4B4B8", "#7FB2FF", "#1F5FD0"),
    "aubergine": ("#F9F7FA", "#171219", "#33203F", "#F8F4FA", "#C9B4D4", "#F2A7C3", "#6A3488"),
    "paper": ("#FBFAF7", "#181613", "#ECE8DF", "#26231E", "#5F594E", "#C8452B", "#26231E"),
}
