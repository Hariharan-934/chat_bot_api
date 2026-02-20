from fastapi import FastAPI ,Body

app = FastAPI()
movie_details =[
    {'title':'sirai',"cast":"vijay","type":"action","language":"tamil","verdict":"industrial hit","budget":150,"collection":650},
    {'title':'RRR',"cast":"ajith","type":"comedy","language":"telugu","verdict":"industrial hit","budget":10,"collection":200},
    {'title':'kaththi',"cast":"kamal","type":"action","language":"kannada","verdict":"average","budget":1500,"collection":2500},
    {'title':'pushpa',"cast":"vijay","type":"family","language":"tamil","verdict":"industrial hit","budget":100,"collection":550},
    {'title':'padaiyappa',"cast":"ajith","type":"action","language":"malayalam","verdict":"flop","budget":15,"collection":25}
]
@app.get("/")
def index():
    return{"Name":"jagan"}


@app.get("/movie_details")
def get_all_movies():
    return movie_details

@app.get('/movie/{movie_name}')
def read_movie_by_name(movie_name):
    for movie in movie_details:
     if movie['title'].casefold() == movie_name.casefold():
        return movie

@app.get('/movietype/{movie_type}')
def grt_movie_by_type(movie_type):
   movies =[]
   for movie in movie_details:
      if movie['type'].casefold()==movie_type.casefold():
         movies.append(movie)
   return movies

@app.get('/m/{verdict}/{language}')
def grt_movie_by_verdict_and_language(verdict,language):
   movies =[]
   for movie in movie_details:
       if  movie['verdict'].casefold() == verdict.casefold() and movie['language'].casefold()==language.casefold():
         movies.append(movie)
   return movies

@app.get('/m/{budget}/{collection}')
def grt_movie_collection_more_then_budget(budget,collection):
   movies =[]
   for movie in movie_details:
       if  movie['budget'].casefold() == budget.casefold() and movie['collection'].casefold()==collection.casefold() and  movie['budget'] >= 4* movie['collection']:
         movies.append(movie)
   return movies

# to add new movie details
@app.post('/m/create')
def add_new_movie(new_movie=Body()):
   movie_details.append(new_movie)

# to update movie details
@app.put('/movie/update')
def update_movie(update_movie=Body()):
   for i in range(len(movie_details)):
      if movie_details[i].get('title').casefold()== update_movie['title'].casefold():
         movie_details[i]=update_movie
   return "update sucessfull"

# to delete exsisting details
@app.delete('/movie/delete/{movie_title}')
def delete_movie(movie_title):
   for i in range(len(movie_details)):
      if movie_details[i].get('title').casefold()== movie_title.casefold():
         movie_details.pop(i)
         break
   return "movie deleted sucessfully"

@app.get('/all/{movi}')
def get_m(movi:str,di:str):
    allm=[]
    for movies in movie_details:
        if movies['type'].casefold()==movi.casefold() and movies['cast'].casefold()==di.casefold():
            allm.append(movies)
    return allm

@app.get('/getmoviesdt')
def get_m(movi:str,di:str):
    allm=[]
    for movies in movie_details:
        if movies['type'].casefold()==movi.casefold() and movies['cast'].casefold()==di.casefold():
            allm.append(movies)
    return allm