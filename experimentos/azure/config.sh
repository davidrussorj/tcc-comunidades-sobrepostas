# Configuração comum dos scripts do Azure do TCC. Edite aqui, não nos outros arquivos.
# Todos os comandos usam um perfil separado do az (não toca na conta antiga).
export AZURE_CONFIG_DIR="$HOME/.azure-tcc"

GRUPO="tcc-hedonic"                  # grupo de recursos: apagar o grupo apaga tudo
REGIAO="eastus"
VM="tcc-hedonic-vm"
TAMANHO="${TAMANHO:-Standard_FX4ms_v2}" # 4 vCPUs, 84 GB: cabe na cota de avaliação (4 vCPUs); ~US$ 0,44/h
DISCO_GB="${DISCO_GB:-256}"           # disco do sistema (Premium SSD)
USUARIO="tcc"
CHAVE="$HOME/.ssh/tcc_azure"          # chave SSH só para esta máquina
IMAGEM="Canonical:ubuntu-24_04-lts:server:latest"
HEDONIC_COMMIT="1440ff8"              # hedonic 2.0.0 (o mesmo da máquina local)

ip_da_vm() { az vm show -d -g "$GRUPO" -n "$VM" --query publicIps -o tsv; }
ssh_vm()   { ssh -i "$CHAVE" -o StrictHostKeyChecking=accept-new "$USUARIO@$(ip_da_vm)" "$@"; }
