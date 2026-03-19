

repository_url=git@github.com:postinvoice/record-invoice-backend.git
repository_dir=/root/record-invoice-backend

cd /

cd /root

if [ -d "$repository_dir" ];then
    echo "pulling ..."
    cd "$repository_dir"
    git pull
else
    echo "cloning repository..."
    git clone "$repository_url"
    cd "$repository_dir"
fi


cp -r /root/record-invoice-backend/src/apps \
    /root/record-invoice-backend/src/config \
    /root/record-invoice-backend/src/logs \
    /root/record-invoice-backend/src/docker \
    /root/record-invoice-backend/src/sync.sh \
    /root/record-invoice-backend/src/manage.py \
    /app/

echo "synced"
