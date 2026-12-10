from statistics import fmean


def summary(moves):
    graded = [m for m in moves if m["cp_before"] is not None]
    def average(key, group):
        values = [m[key] for m in group]
        return round(fmean(values), 2) if values else None
    winning = [m for m in graded if m["cp_before"]*(1 if m["side"]=="white" else -1)>300]
    return dict(combat_accuracy=average("strict_accuracy",[m for m in graded if m["is_competitive"]]),
                strict_accuracy=average("strict_accuracy",graded), finishing_accuracy=average("strict_accuracy",winning),
                practical_accuracy=average("accuracy",graded), acpl=average("cpl_loss",graded),
                top1_rate=round(100*fmean(m["is_top1"] for m in graded),2) if graded else None)
