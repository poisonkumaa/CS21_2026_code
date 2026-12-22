"""探索結果を見て追加した、保存4の候補範囲をそろえた対照試行。"""
from bands import DATA, SIZES, standard, name, read, execute_batch, verify
from variants import extra

def paired_grid():
    all_configs={**standard(),**extra()}
    existing=read(DATA/'selected.json')
    needed=[name(n,4,k) for n in SIZES for k in ['H2','R2','H8','R8','descH','descR']]
    grid={k:all_configs[k] for k in needed if k not in existing}
    verify(len(grid)==11,'追加条件が予定と一致しません')
    return grid

if __name__=='__main__':
    execute_batch('matched',paired_grid())
