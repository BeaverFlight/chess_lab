"""Single source of truth for the effective analysis budget."""


def analysis_budget(config):
    mode = getattr(config,"analysis_mode",None)
    if mode == "fast":
        return config.fast_depth,config.fast_depth,config.fast_multipv,config.fast_multipv
    if mode == "research":
        return config.research_depth,config.research_depth,config.research_multipv,config.research_multipv
    return (config.quick_depth,config.deep_depth,
            getattr(config,"quick_multipv",2),getattr(config,"deep_multipv",3))
